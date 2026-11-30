"""Tests for Progressive Per-Round Mobile Eager Loading & Discord-vs-Fightcade Username Isolation."""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

from fightcade_analysis.byoc_r2 import save_byoc_config, sync_match_to_byoc
from fightcade_analysis.companion_bridge import complete_pairing, issue_pairing_code
from fightcade_analysis.match_catalog import ProcessingQueue
from fightcade_analysis.remote_jobs import execute_remote_job

WEB_DIR = Path(__file__).resolve().parents[1] / "src" / "fightcade_analysis" / "web"


def _seed_cloud_token(token: str, data_dir: Path) -> None:
    code = issue_pairing_code(data_dir)["code"]
    complete_pairing(code, origin="https://fightcadelab.com", cloud_token=token, cloud_user_id="usr_prog", data_dir=data_dir)


def _write_manifest_rounds(data_dir: Path, qid: str, round_ids: list[int], *, in_progress: bool, with_overlay: bool = False) -> Path:
    rep_dir = data_dir / "replays" / qid
    rep_dir.mkdir(parents=True, exist_ok=True)
    rounds = []
    for rid in round_ids:
        fname = f"r{rid:02d}.mp4"
        (rep_dir / fname).write_bytes(b"\x00\x00\x00\x18ftypisom" + (b"\x01" * 2048))
        if with_overlay and rid == 1:
            (rep_dir / f"r{rid:02d}_overlay.json").write_text(json.dumps({"frames": []}), encoding="utf-8")
        rounds.append(
            {
                "round_id": rid,
                "filename": fname,
                "start_gf": rid * 2000,
                "end_gf": rid * 2000 + 1800,
                "frame_count": 1800,
                "fps": 60,
                "duration_s": 30.0,
                "p1_char": 4,
                "p2_char": 14,
                "p1_char_name": "Ken",
                "p2_char_name": "Akuma",
                "winner": 1,
                "hp_curve": [[0, 160, 160], [1800, 80, 0]],
                "markers": [],
            }
        )
    mf_path = rep_dir / "manifest.json"
    mf_path.write_text(
        json.dumps(
            {
                "version": 3,
                "quark_id": qid,
                "perspective": 1,
                "in_progress": in_progress,
                "expected_rounds": 3,
                "p1": {"side": 1, "name": "Blankas_Balls", "rank_letter": "A", "char_id": 4, "char_name": "Ken", "chars": ["Ken"]},
                "p2": {"side": 2, "name": "Opp", "rank_letter": "B", "char_id": 14, "char_name": "Akuma", "chars": ["Akuma"]},
                "round_count": len(rounds),
                "total_duration_s": 30.0 * len(rounds),
                "rounds": rounds,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return mf_path


def test_sync_match_to_byoc_incremental_skip_keys_and_zero_put_final_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    qid = "1795592000001-1010"
    _seed_cloud_token("fcl_prog_byoc_tok_12345", tmp_path)
    save_byoc_config(
        {
            "account_id": "0123456789abcdef0123456789abcdef",
            "bucket_name": "prog-test-bucket",
            "access_key_id": "AKIA_PROG_TEST_KEY",
            "secret_access_key": "super-secret-prog-key-value",
            "cap_gb": 9.0,
            "auto_sync": True,
            "synced_matches": {},
        },
        data_dir=tmp_path,
    )

    put_keys: list[str] = []
    posted_manifests: list[dict[str, Any]] = []

    def _fake_put(_cfg: dict[str, Any], key: str, *_a: Any, **_kw: Any) -> None:
        put_keys.append(key)

    def _fake_cloud_req(method: str, path: str, **kw: Any) -> dict[str, Any]:
        if method == "POST" and path == "/api/byoc/matches":
            posted_manifests.append(kw["json_body"]["manifest"])
        return {"ok": True}

    monkeypatch.setattr("fightcade_analysis.byoc_r2.put_object", _fake_put)
    monkeypatch.setattr("fightcade_analysis.byoc_r2._cloud_request", _fake_cloud_req)

    # Pass 1: Round 1 + overlay, in_progress=True
    _write_manifest_rounds(tmp_path, qid, [1], in_progress=True, with_overlay=True)
    r1 = sync_match_to_byoc(qid, data_dir=tmp_path, in_progress=True)
    assert r1["ok"] is True
    assert r1["in_progress"] is True
    assert r1["uploaded_objects"] == 2
    assert set(put_keys) == {f"replays/{qid}/r01.mp4", f"replays/{qid}/r01_overlay.json.gz"}
    assert posted_manifests[-1]["in_progress"] is True
    assert posted_manifests[-1]["expected_rounds"] == 3
    uploaded_so_far = set(r1["all_keys"])

    # Pass 2: Round 2 added, skip_keys skips Round 1 MP4 + overlay
    put_keys.clear()
    _write_manifest_rounds(tmp_path, qid, [1, 2], in_progress=True, with_overlay=True)
    r2 = sync_match_to_byoc(qid, data_dir=tmp_path, skip_keys=uploaded_so_far, in_progress=True)
    assert r2["uploaded_objects"] == 1
    assert put_keys == [f"replays/{qid}/r02.mp4"]
    assert len(r2["all_keys"]) == 3
    assert posted_manifests[-1]["in_progress"] is True
    assert len(posted_manifests[-1]["rounds"]) == 2
    uploaded_so_far.update(r2["all_keys"])

    # Pass 3 (final): all keys already uploaded -> ZERO R2 PUT calls, flips in_progress=False!
    put_keys.clear()
    _write_manifest_rounds(tmp_path, qid, [1, 2], in_progress=False, with_overlay=True)
    r3 = sync_match_to_byoc(qid, data_dir=tmp_path, skip_keys=uploaded_so_far, in_progress=False)
    assert r3["uploaded_objects"] == 0
    assert put_keys == []
    assert r3["in_progress"] is False
    assert posted_manifests[-1]["in_progress"] is False
    # Local byoc_r2.json synced_matches stores ALL keys (never loses earlier rounds on skip_keys pass!)
    saved_cfg = json.loads((tmp_path / "byoc_r2.json").read_text(encoding="utf-8"))
    assert set(saved_cfg["synced_matches"][qid]["keys"]) == uploaded_so_far


def test_execute_remote_job_progressive_per_round_upload_and_final_flip(tmp_path: Path) -> None:
    qid = "1795592000002-2020"
    _seed_cloud_token("fcl_exec_prog_tok_12345", tmp_path)

    class _FakeResp:
        status_code = 200
        content = b'{"ok":true}'

        def json(self) -> dict[str, Any]:
            return {"ok": True}

    patches: list[dict[str, Any]] = []

    class _PatchSess:
        def patch(self, _url: str, **kw: Any) -> _FakeResp:
            patches.append(dict(kw.get("json") or {}))
            return _FakeResp()

    class _ProgressiveQueue:
        def __init__(self) -> None:
            self._tick = 0

        def enqueue(self, _qid: str, **_kw: Any) -> dict[str, Any]:
            return {"quark_id": _qid, "state": "queued"}

        def jobs_by_quark(self) -> dict[str, dict[str, Any]]:
            self._tick += 1
            if self._tick == 1:
                _write_manifest_rounds(tmp_path, qid, [1], in_progress=True)
                return {qid: {"state": "running", "progress_done": 1, "progress_total": 2, "message": "Streaming R1..."}}
            if self._tick == 2:
                _write_manifest_rounds(tmp_path, qid, [1, 2], in_progress=True)
                return {qid: {"state": "running", "progress_done": 2, "progress_total": 2, "message": "Streaming R2..."}}
            _write_manifest_rounds(tmp_path, qid, [1, 2], in_progress=False)
            return {qid: {"state": "done", "progress_done": 2, "progress_total": 2, "message": "Ready (2 rounds)"}}

    sync_calls: list[dict[str, Any]] = []

    def _fake_sync(sync_qid: str, *, data_dir: Path, session: Any = None, skip_keys: set[str] | None = None, in_progress: bool | None = None) -> dict[str, Any]:
        mf = json.loads((data_dir / "replays" / sync_qid / "manifest.json").read_text(encoding="utf-8"))
        rcnt = len(mf["rounds"])
        all_k = [f"replays/{sync_qid}/r{r['round_id']:02d}.mp4" for r in mf["rounds"]]
        sync_calls.append({"skip_keys": set(skip_keys or ()), "in_progress": in_progress, "round_count": rcnt})
        return {"ok": True, "round_count": rcnt, "all_keys": all_k, "in_progress": bool(in_progress), "total_bytes": rcnt * 2048}

    res = execute_remote_job(
        {"id": "rjob_prog_1", "kind": "process_match", "quark_id": qid, "perspective": 1, "target_username": "Blankas_Balls"},
        data_dir=tmp_path,
        proc_queue=_ProgressiveQueue(),  # type: ignore[arg-type]
        sync_match_fn=_fake_sync,
        push_catalog_fn=lambda *_a, **_kw: {"ok": True},
        session=_PatchSess(),  # type: ignore[arg-type]
        poll_interval_s=0.0,
        sleep_fn=lambda _s: None,
    )

    assert res["ok"] is True
    assert res["result"]["synced_rounds"] == 2
    assert res["result"]["in_progress"] is False

    # 3 sync calls: R1 (in_progress=True), R2 (skip R1, in_progress=True), Final (skip R1+R2, in_progress=False)
    assert len(sync_calls) == 3
    assert sync_calls[0] == {"skip_keys": set(), "in_progress": True, "round_count": 1}
    assert sync_calls[1] == {"skip_keys": {f"replays/{qid}/r01.mp4"}, "in_progress": True, "round_count": 2}
    assert sync_calls[2] == {
        "skip_keys": {f"replays/{qid}/r01.mp4", f"replays/{qid}/r02.mp4"},
        "in_progress": False,
        "round_count": 2,
    }

    # Mid-stream PATCHes reported synced_rounds=1 and synced_rounds=2 with in_progress=True before final done
    prog_results = [p.get("result") for p in patches if isinstance(p.get("result"), dict) and p.get("status") == "running"]
    assert {"synced_rounds": 1, "in_progress": True} in prog_results
    assert {"synced_rounds": 2, "in_progress": True} in prog_results
    assert patches[-1]["status"] == "done"
    assert patches[-1]["result"]["in_progress"] is False


def test_processing_queue_skips_auto_byoc_sync_for_remote_source_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    qid_remote = "1795592000003-3030"
    qid_manual = "1795592000004-4040"
    _write_manifest_rounds(tmp_path, qid_remote, [1], in_progress=False)
    _write_manifest_rounds(tmp_path, qid_manual, [1], in_progress=False)
    (tmp_path / "personal").mkdir(parents=True, exist_ok=True)
    for qid in (qid_remote, qid_manual):
        (tmp_path / "personal" / f"{qid}.parquet").write_bytes(b"PAR1stub")

    byoc_calls: list[str] = []
    q = ProcessingQueue(
        data_dir=tmp_path,
        scan_fn=lambda *a, **kw: {"ok": True},
        render_fn=lambda *a, **kw: {"round_count": 1},
        is_live_match_fn=lambda: False,
        stream_cooldown_range=(0.0, 0.0),
    )
    monkeypatch.setattr(q, "_trigger_byoc_auto_sync", lambda qid: byoc_calls.append(qid))

    q.enqueue(qid_remote, perspective=1, source="remote")
    q.enqueue(qid_manual, perspective=1, source="manual")
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        jobs = q.jobs_by_quark()
        if jobs.get(qid_remote, {}).get("state") == "done" and jobs.get(qid_manual, {}).get("state") == "done":
            break
        time.sleep(0.05)
    q.stop()

    assert q.jobs_by_quark()[qid_remote]["state"] == "done"
    assert q.jobs_by_quark()[qid_manual]["state"] == "done"
    assert byoc_calls == [qid_manual]


def test_frontend_eager_remote_studio_ui_and_discord_username_isolation() -> None:
    """Verify loadAuthState/probeLocalCompanion username isolation, eager mobile CTA, toast, and Studio TTL refresh."""
    harness = r"""
const vm = require("vm");
const fs = require("fs");

const elements = {};
function makeEl(id, extra = {}) {
  const classes = new Set(extra.classes || []);
  const el = {
    id,
    value: extra.value || "",
    textContent: "",
    innerHTML: "",
    disabled: false,
    dataset: extra.dataset || {},
    classList: {
      add: (c) => classes.add(c),
      remove: (c) => classes.delete(c),
      toggle: (c, force) => {
        if (force === undefined) {
          if (classes.has(c)) classes.delete(c); else classes.add(c);
        } else if (force) classes.add(c);
        else classes.delete(c);
      },
      contains: (c) => classes.has(c),
    },
  };
  elements[id] = el;
  return el;
}

makeEl("matchesFilterCard");
makeEl("matchesUsernameRow");
makeEl("matchesRefreshRow");
makeEl("usernameInput");
makeEl("btnResetUser", { classes: ["hidden"] });
makeEl("btnRefresh");
makeEl("charFilterRow", { classes: ["hidden"] });
makeEl("selfCharFilter");
makeEl("oppCharFilter");
makeEl("btnClearCharFilter", { classes: ["hidden"] });
makeEl("cntAll");
makeEl("cntReady");
makeEl("cntUnproc");
makeEl("cntNotes");
makeEl("lastRefreshedText");
makeEl("matchList");
makeEl("authControls");
makeEl("accountMenu");

const toasts = [];
const storage = new Map();

const ctx = {
  window: {
    __FC_BOOTSTRAP__: { mode: "hosted_web", defaultUsername: "" },
    location: { origin: "https://fightcadelab.com", pathname: "/", search: "", hash: "#matches" },
    addEventListener() {},
  },
  document: {
    hidden: false,
    getElementById: (id) => elements[id] || null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
  },
  localStorage: {
    getItem: (k) => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: (k) => storage.delete(k),
  },
  navigator: { userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64)" },
  URL,
  URLSearchParams,
  console,
  setTimeout: () => 1,
  clearTimeout: () => {},
  setInterval: () => 2,
  clearInterval: () => {},
  toast: (msg) => toasts.push(String(msg)),
  formatMatchLabelHtml: (m) => `<span>${m.p1_name} vs ${m.p2_name}</span>`,
  formatTimestampWithTz: (_d, s) => String(s || ""),
  isProCorpusEnabled: () => false,
  syncModeAndStatusChrome: () => {},
  applyStudioHeader: () => {},
  renderMatchAndRoundTabs: () => {},
  renderStudioSetMetaCard: () => {},
  curRound: () => ({ round_id: 1 }),
};

vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf-8"), ctx);
vm.runInContext(fs.readFileSync(process.argv[2], "utf-8"), ctx);
vm.runInContext(fs.readFileSync(process.argv[3], "utf-8"), ctx);

// Override UI hooks AFTER loading state.js/matches.js/studio.js so we capture toasts cleanly
ctx.toast = (msg) => toasts.push(String(msg));
ctx.syncModeAndStatusChrome = () => {};
ctx.applyStudioHeader = () => {};
ctx.renderMatchAndRoundTabs = () => {};
ctx.renderStudioSetMetaCard = () => {};
ctx.curRound = () => ({ round_id: 1 });
ctx.formatMatchLabelHtml = (m) => `<span>${m.p1_name} vs ${m.p2_name}</span>`;
ctx.formatTimestampWithTz = (_d, s) => String(s || "");

(async () => {
  // 1. loadAuthState with fightcade_username=null MUST NOT set state.username to discord_username
  ctx.api = async (p) => {
    if (p === "/api/auth/me") {
      return {
        ok: true,
        authenticated: true,
        user: { user_id: "u1", discord_username: "MyDiscordHandle", fightcade_username: null, has_companion: true },
        has_byoc: true,
        has_companion: true,
      };
    }
    return { ok: true };
  };
  vm.runInContext(`state.username = "";`, ctx);
  await ctx.loadAuthState();
  const usernameAfterAuthNullFc = vm.runInContext(`state.username`, ctx);

  // 2. When Companion connects locally, _effectiveDefaultUser() returns capabilities.owner
  vm.runInContext(`
    state.capabilities.owner = "Blankas_Balls";
    state.companionConnected = true;
    state.companionBridge.connected = true;
  `, ctx);
  const localDefaultUser = ctx._effectiveDefaultUser();

  // 3. Hosted remote mode: renderMatchList shows Open in Studio (1–1R) + progress bar while job is running with synced_rounds=1
  vm.runInContext(`
    state.companionConnected = false;
    state.companionBridge.connected = false;
    state.activeView = "matches";
    state.hostedByocConnected = true;
    state.remoteCompanionOnline = true;
    state.remoteLookupUsername = "deshiken";
    state.remoteDefaultUsername = "Blankas_Balls";
    state.matches = [{
      quark_id: "1795592000009-9999",
      p1_name: "deshiken",
      p2_name: "kuroda",
      perspective: 1,
      status: "unprocessed",
      local_status: "unprocessed",
      byoc_synced: false,
      mobile_round_count: 0,
      round_count: 0,
      notes_count: 0
    }];
    state.remoteJobs = [{
      id: "rjob_eager_1",
      kind: "process_match",
      status: "running",
      quark_id: "1795592000009-9999",
      progress_done: 1,
      progress_total: 3,
      message: "Streaming R1...",
      result: { synced_rounds: 0, in_progress: true }
    }];
    _upsertRemoteJobInState(state.remoteJobs[0]);
  `, ctx);

  // Poll transition from synced_rounds 0 -> 1 triggers toast + Open in Studio (1–1R)
  ctx.api = async (p) => {
    if (p === "/api/remote-jobs") {
      return {
        ok: true,
        companion_online: true,
        jobs: [{
          id: "rjob_eager_1",
          kind: "process_match",
          status: "running",
          quark_id: "1795592000009-9999",
          progress_done: 1,
          progress_total: 3,
          message: "Streaming R1...",
          result: { synced_rounds: 1, in_progress: true }
        }],
      };
    }
    if (p.startsWith("/api/replays/1795592000009-9999/manifest")) {
      return {
        ok: true,
        manifest: { quark_id: "1795592000009-9999", in_progress: true, rounds: [{ round_id: 1 }, { round_id: 2 }] },
      };
    }
    return { ok: true };
  };

  await ctx.pollRemoteJobs();
  const eagerCardHtml = elements.matchList.innerHTML;

  // 4. pollStudioLiveManifest updates state.manifestFetchedAt
  vm.runInContext(`
    state.activeView = "studio";
    state.manifestFetchedAt = 12345;
    state.activeManifest = { quark_id: "1795592000009-9999", in_progress: true, perspective: 1, rounds: [{ round_id: 1 }] };
  `, ctx);
  await ctx.pollStudioLiveManifest("1795592000009-9999");
  const fetchedAtAfterPoll = vm.runInContext(`state.manifestFetchedAt`, ctx);

  console.log(JSON.stringify({
    usernameAfterAuthNullFc,
    localDefaultUser,
    eagerCardHtml,
    toasts,
    fetchedAtAfterPoll,
  }));
})().catch(e => { console.error(e); process.exit(1); });
"""
    proc = subprocess.run(
        [
            "node",
            "-e",
            harness,
            str(WEB_DIR / "js" / "state.js"),
            str(WEB_DIR / "js" / "matches.js"),
            str(WEB_DIR / "js" / "studio.js"),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ},
        check=False,
        timeout=15,
    )
    assert proc.returncode == 0, f"Node VM harness failed:\n{proc.stderr}"
    out = json.loads(proc.stdout)

    assert out["usernameAfterAuthNullFc"] == ""
    assert out["localDefaultUser"] == "Blankas_Balls"
    assert "Open in Studio (1–1R)" in out["eagerCardHtml"]
    assert "prog-bar" in out["eagerCardHtml"]
    assert any("Round 1 ready to watch! Tap Open in Studio." in t for t in out["toasts"])
    assert out["fetchedAtAfterPoll"] > 12345

    # Zero em dashes and zero Cloudflare/(R2) vendor jargon
    combined = "\n".join([out["eagerCardHtml"], *out["toasts"]])
    assert "—" not in combined
    assert "cloudflare" not in combined.lower()
    assert "(R2)" not in combined
