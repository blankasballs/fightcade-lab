"""Tests for Mobile-Initiated Remote Replay Lookup, PC Processing & Auto-Sync (Companion + Web UI + Diagnostics Guard)."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from fightcade_analysis.companion_bridge import complete_pairing, get_cloud_token, issue_pairing_code
from fightcade_analysis.diagnostics import send_diagnostic_report
from fightcade_analysis.remote_jobs import (
    RemoteJobPoller,
    execute_remote_job,
    push_catalog_snapshot_to_cloud,
)

WEB_DIR = Path(__file__).resolve().parents[1] / "src" / "fightcade_analysis" / "web"


def _seed_cloud_token(token: str, data_dir: Path) -> None:
    code = issue_pairing_code(data_dir)["code"]
    complete_pairing(code, origin="https://fightcadelab.com", cloud_token=token, cloud_user_id="usr_test", data_dir=data_dir)


class _FakeResponse:
    def __init__(self, status_code: int = 200, body: dict[str, Any] | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._body = body
        self.text = text or (json.dumps(body) if body is not None else "")
        self.content = self.text.encode("utf-8")

    def json(self) -> dict[str, Any]:
        return dict(self._body or {})


class _RecordingSession:
    def __init__(self, responses: dict[tuple[str, str], list[_FakeResponse]] | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self._responses = responses or {}

    def _dispatch(self, method: str, url: str, **kwargs: Any) -> _FakeResponse:
        self.calls.append({"method": method, "url": url, "json": kwargs.get("json"), "headers": kwargs.get("headers")})
        for (m, suffix), queue in self._responses.items():
            if m == method and url.endswith(suffix) and queue:
                return queue.pop(0) if len(queue) > 1 else queue[0]
        return _FakeResponse(200, {"ok": True})

    def get(self, url: str, **kwargs: Any) -> _FakeResponse:
        return self._dispatch("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> _FakeResponse:
        return self._dispatch("POST", url, **kwargs)

    def put(self, url: str, **kwargs: Any) -> _FakeResponse:
        return self._dispatch("PUT", url, **kwargs)

    def patch(self, url: str, **kwargs: Any) -> _FakeResponse:
        return self._dispatch("PATCH", url, **kwargs)


def test_diagnostics_disabled_by_env_guard_blocks_all_sends(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """FC_DISABLE_DIAGNOSTICS=1 (enabled by tests/conftest.py) must block both auto and manual sends."""
    monkeypatch.setenv("FC_DISABLE_DIAGNOSTICS", "1")
    called = False

    class _NeverCallSess:
        def post(self, *a: Any, **kw: Any) -> Any:
            nonlocal called
            called = True
            raise AssertionError("HTTP post should never be called when FC_DISABLE_DIAGNOSTICS=1")

    for manual_flag in (False, True):
        res = send_diagnostic_report(
            tmp_path,
            source="companion",
            event_kind="test_guard",
            user_note="test",
            manual=manual_flag,
            async_send=False,
            session=_NeverCallSess(),
        )
        assert res == {"ok": False, "skipped": True, "reason": "disabled_by_env"}
    assert called is False


def test_push_catalog_snapshot_skips_when_unpaired_or_no_byoc_and_pushes_when_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Unpaired -> skipped
    r0 = push_catalog_snapshot_to_cloud("jaguar", data_dir=tmp_path)
    assert r0["skipped"] is True
    assert r0["reason"] == "cloud_not_connected"

    # 2. Paired but BYOC disconnected -> skipped
    _seed_cloud_token("fcl_test_remote_token_12345678", data_dir=tmp_path)
    monkeypatch.setattr("fightcade_analysis.remote_jobs.get_byoc_status", lambda *a, **kw: {"connected": False})
    r1 = push_catalog_snapshot_to_cloud("jaguar", data_dir=tmp_path)
    assert r1["skipped"] is True
    assert r1["reason"] == "byoc_not_connected"

    # 3. Paired + BYOC connected -> compacts up to 60 matches and PUTs /api/companion/catalog
    monkeypatch.setattr("fightcade_analysis.remote_jobs.get_byoc_status", lambda *a, **kw: {"connected": True})
    fake_matches = [
        {
            "quark_id": f"1795572328477-{1000 + i}",
            "game_id": "sfiii3nr1",
            "date": 1795572328477 - i * 1000,
            "date_str": "2026-11-29 12:00",
            "duration_s": 180,
            "ranked": True,
            "perspective": 1,
            "p1_name": "deshiken",
            "p2_name": f"opp_{i}",
            "p1_char_name": "Ken",
            "p2_char_name": "Chun-Li",
            "p1_chars": ["Ken"],
            "p2_chars": ["Chun-Li"],
            "self_player_name": "deshiken",
            "opp_player_name": f"opp_{i}",
            "self_char_name": "Ken",
            "opp_char_name": "Chun-Li",
            "self_chars": ["Ken"],
            "opp_chars": ["Chun-Li"],
            "status": "ready" if i == 0 else "unprocessed",
            "round_count": 3 if i == 0 else 0,
        }
        for i in range(65)
    ]
    monkeypatch.setattr(
        "fightcade_analysis.remote_jobs.list_matches",
        lambda **kw: {"matches": fake_matches, "last_refreshed": "2026-11-29T12:00:00Z"},
    )
    sess = _RecordingSession(
        {("PUT", "/api/companion/catalog"): [_FakeResponse(200, {"ok": True, "count": 60})]}
    )
    r2 = push_catalog_snapshot_to_cloud("deshiken", data_dir=tmp_path, is_default_user=False, session=sess)
    assert r2["ok"] is True
    assert len(sess.calls) == 1
    sent_body = sess.calls[0]["json"]
    assert sent_body["username"] == "deshiken"
    assert sent_body["is_default_user"] is False
    assert len(sent_body["matches"]) == 60
    assert sent_body["matches"][0]["local_status"] == "ready"
    assert sent_body["matches"][1]["local_status"] == "unprocessed"

    # 4. HTTP 401 clears stored cloud_token
    sess_401 = _RecordingSession({("PUT", "/api/companion/catalog"): [_FakeResponse(401, {"ok": False})]})
    r3 = push_catalog_snapshot_to_cloud("deshiken", data_dir=tmp_path, session=sess_401)
    assert r3["unauthorized"] is True
    assert get_cloud_token(tmp_path) is None


def test_execute_remote_job_refresh_process_fastpath_render_and_redacted_error(tmp_path: Path) -> None:
    _seed_cloud_token("fcl_exec_token_1234567890", data_dir=tmp_path)

    # 1. refresh_history job
    sess1 = _RecordingSession()
    pushed: list[str] = []
    res1 = execute_remote_job(
        {"id": "rjob_ref1", "kind": "refresh_history", "target_username": "deshiken", "payload": {"load_older": True}},
        data_dir=tmp_path,
        refresh_fn=lambda uname, load_older, data_dir: {"username": uname, "fetched": 12, "added": 4, "total": 25},
        push_catalog_fn=lambda uname, **kw: pushed.append(uname) or {"ok": True},
        session=sess1,
    )
    assert res1["ok"] is True
    assert res1["result"]["fetched"] == 12
    assert pushed == ["deshiken"]
    assert sess1.calls[0]["json"]["status"] == "running"
    assert sess1.calls[-1]["json"]["status"] == "done"

    # 2. process_match fast-path (already rendered locally -> skips ProcessingQueue!)
    qid_fast = "1795572328477-5555"
    rep_dir = tmp_path / "replays" / qid_fast
    rep_dir.mkdir(parents=True, exist_ok=True)
    (rep_dir / "r01.mp4").write_bytes(b"\x00\x00\x00\x18ftypisom")
    (rep_dir / "manifest.json").write_text(
        json.dumps({"quark_id": qid_fast, "rounds": [{"round_id": 1, "filename": "r01.mp4"}]}),
        encoding="utf-8",
    )

    class _FailIfEnqueuedQueue:
        def enqueue(self, *a: Any, **kw: Any) -> Any:
            raise AssertionError("Should skip FBNeo ProcessingQueue when already rendered locally!")

    synced_qids: list[str] = []
    sess2 = _RecordingSession()
    res2 = execute_remote_job(
        {"id": "rjob_fast1", "kind": "process_match", "quark_id": qid_fast, "perspective": 2, "target_username": "deshiken"},
        data_dir=tmp_path,
        proc_queue=_FailIfEnqueuedQueue(),  # type: ignore[arg-type]
        sync_match_fn=lambda qid, **kw: synced_qids.append(qid) or {"ok": True, "bytes": 4096},
        push_catalog_fn=lambda uname, **kw: {"ok": True},
        session=sess2,
    )
    assert res2["ok"] is True
    assert res2["result"]["skipped_render"] is True
    assert synced_qids == [qid_fast]
    assert sess2.calls[-1]["json"]["status"] == "done"
    assert sess2.calls[-1]["json"]["message"] == "Ready to watch"

    # 3. process_match full render path -> forwards progress ticks then syncs BYOC
    qid_full = "1795572328477-6666"

    class _FakeProcQueue:
        def __init__(self) -> None:
            self.enqueued: list[tuple[str, int, str]] = []
            self._ticks = 0

        def enqueue(self, qid: str, *, perspective: int = 1, source: str = "manual", **kw: Any) -> dict[str, Any]:
            self.enqueued.append((qid, perspective, source))
            return {"quark_id": qid, "state": "queued"}

        def jobs_by_quark(self) -> dict[str, dict[str, Any]]:
            self._ticks += 1
            if self._ticks == 1:
                return {qid_full: {"state": "running", "progress_done": 1, "progress_total": 3, "message": "Rendering round 1/3"}}
            if self._ticks == 2:
                return {qid_full: {"state": "running", "progress_done": 2, "progress_total": 3, "message": "Rendering round 2/3"}}
            return {qid_full: {"state": "done", "progress_done": 3, "progress_total": 3, "message": "Done"}}

    fake_q = _FakeProcQueue()
    sess3 = _RecordingSession()
    synced_qids.clear()
    res3 = execute_remote_job(
        {"id": "rjob_full1", "kind": "process_match", "quark_id": qid_full, "perspective": 1, "target_username": "deshiken"},
        data_dir=tmp_path,
        proc_queue=fake_q,  # type: ignore[arg-type]
        sync_match_fn=lambda qid, **kw: synced_qids.append(qid) or {"ok": True, "bytes": 8192},
        push_catalog_fn=lambda uname, **kw: {"ok": True},
        session=sess3,
        poll_interval_s=0.0,
        sleep_fn=lambda _s: None,
    )
    assert res3["ok"] is True
    assert res3["result"]["skipped_render"] is False
    assert fake_q.enqueued == [(qid_full, 1, "remote")]
    assert synced_qids == [qid_full]
    progress_msgs = [c["json"].get("message") for c in sess3.calls]
    assert "Rendering round 1/3" in progress_msgs
    assert "Rendering round 2/3" in progress_msgs
    assert sess3.calls[-1]["json"]["status"] == "done"

    # 4. Error handling redacts local paths & tokens before PATCHing Cloud
    sess4 = _RecordingSession()
    res4 = execute_remote_job(
        {"id": "rjob_err1", "kind": "sync_byoc", "quark_id": qid_fast},
        data_dir=tmp_path,
        sync_match_fn=lambda qid, **kw: (_ for _ in ()).throw(
            RuntimeError(r"Failed reading C:\Users\SecretPlayer\AppData\file Bearer fcl_leak1234567890")
        ),
        session=sess4,
    )
    assert res4["ok"] is False
    err_patch = sess4.calls[-1]["json"]
    assert err_patch["status"] == "error"
    assert "SecretPlayer" not in err_patch["error_message"]
    assert "fcl_leak1234567890" not in err_patch["error_message"]


def test_remote_job_poller_defers_during_live_match_executes_idle_and_clears_401(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_cloud_token("fcl_poller_tok_123456789", data_dir=tmp_path)
    monkeypatch.setattr("fightcade_analysis.remote_jobs.get_byoc_status", lambda *a, **kw: {"connected": True})

    # 1. Busy in live match -> sends busy_in_match=True and holds
    sess_busy = _RecordingSession(
        {("POST", "/api/companion/jobs/poll"): [_FakeResponse(200, {"ok": True, "job": None, "held_for_live_match": True})]}
    )
    executed: list[dict[str, Any]] = []
    poller_busy = RemoteJobPoller(
        data_dir=tmp_path,
        is_live_match_fn=lambda: True,
        session=sess_busy,  # type: ignore[arg-type]
        execute_fn=lambda j: executed.append(j) or {"ok": True},
    )
    r_busy = poller_busy.poll_once()
    assert r_busy["executed"] is False
    assert r_busy["held_for_live_match"] is True
    assert sess_busy.calls[0]["json"] == {"busy_in_match": True}
    assert executed == []

    # 2. Idle -> claims and executes job
    sess_idle = _RecordingSession(
        {("POST", "/api/companion/jobs/poll"): [_FakeResponse(200, {"ok": True, "job": {"id": "rjob_abc", "kind": "refresh_history"}})]}
    )
    poller_idle = RemoteJobPoller(
        data_dir=tmp_path,
        is_live_match_fn=lambda: False,
        session=sess_idle,  # type: ignore[arg-type]
        execute_fn=lambda j: executed.append(j) or {"ok": True},
    )
    r_idle = poller_idle.poll_once()
    assert r_idle["executed"] is True
    assert r_idle["job_id"] == "rjob_abc"
    assert len(executed) == 1

    # 3. HTTP 401 -> clears cloud token
    sess_401 = _RecordingSession({("POST", "/api/companion/jobs/poll"): [_FakeResponse(401, {"ok": False})]})
    poller_401 = RemoteJobPoller(data_dir=tmp_path, session=sess_401)  # type: ignore[arg-type]
    r_401 = poller_401.poll_once()
    assert r_401["unauthorized"] is True
    assert get_cloud_token(tmp_path) is None


def test_frontend_hosted_mobile_remote_lookup_ui_and_copy_guards() -> None:
    """Verify hosted/mobile BYOC+Companion remote lookup UI, CTAs, presence badges, and copy guards in Node VM."""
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

const filterChips = [
  makeEl("chipAll", { dataset: { filter: "all" } }),
  makeEl("chipReady", { dataset: { filter: "ready" } }),
  makeEl("chipUnproc", { dataset: { filter: "unprocessed" } }),
  makeEl("chipNotes", { dataset: { filter: "notes" } }),
];

const toasts = [];
const apiCalls = [];
const mockJobs = [];
let mockCompanionOnline = true;

const ctx = {
  window: {
    __FC_BOOTSTRAP__: { mode: "hosted_web", defaultUsername: "" },
    location: { origin: "https://fightcadelab.com", pathname: "/", search: "", hash: "#matches" },
    addEventListener() {},
  },
  document: {
    hidden: false,
    getElementById: (id) => elements[id] || null,
    querySelector: (sel) => (sel.includes("#viewMatches") ? elements.matchesFilterCard : null),
    querySelectorAll: (sel) => (sel === "#filterChips .chip" ? filterChips : []),
    addEventListener: () => {},
  },
  localStorage: {
    getItem: () => null,
    setItem: () => {},
    removeItem: () => {},
  },
  navigator: { userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)" },
  URL,
  URLSearchParams,
  console,
  setTimeout,
  clearTimeout,
  setInterval: () => 999,
  clearInterval: () => {},
  toast: (msg) => toasts.push(String(msg)),
  formatMatchLabelHtml: (m) => `<span>${m.self_player_name || m.p1_name} vs ${m.opp_player_name || m.p2_name}</span>`,
  formatTimestampWithTz: (_d, s) => String(s || ""),
  isProCorpusEnabled: () => false,
};

vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf-8"), ctx);
vm.runInContext(fs.readFileSync(process.argv[2], "utf-8"), ctx);

// Override api() for deterministic hosted simulation
ctx.api = async (path, opts = {}) => {
  apiCalls.push({ path, method: (opts && opts.method) || "GET", body: opts && opts.body ? JSON.parse(opts.body) : null });
  if (path.startsWith("/api/matches")) {
    return {
      ok: true,
      matches: [],
      counts: { total: 0, ready: 0, unprocessed: 0, with_notes: 0 },
      available_chars: { self: [], opp: [] },
      byoc_connected: true,
      has_companion: true,
      companion_online: mockCompanionOnline,
      companion_last_seen: "2026-11-29T12:00:00Z",
      default_remote_username: "AliceMain",
    };
  }
  if (path.startsWith("/api/remote-catalog")) {
    return {
      ok: true,
      username: "deshiken",
      default_username: "AliceMain",
      cached: true,
      searched_usernames: [
        { username: "AliceMain", is_default_user: true },
        { username: "deshiken", is_default_user: false },
      ],
      last_refreshed: "2026-11-29T12:01:00Z",
      companion_online: mockCompanionOnline,
      companion_last_seen: "2026-11-29T12:00:00Z",
      byoc_connected: true,
      has_companion: true,
      matches: [
        { quark_id: "1795572328477-1111", p1_name: "deshiken", p2_name: "kuroda", self_player_name: "deshiken", opp_player_name: "kuroda", self_char_name: "Ken", opp_char_name: "Q", self_chars: ["Ken"], opp_chars: ["Q"], perspective: 1, status: "ready", local_status: "ready", byoc_synced: true, round_count: 3, notes_count: 0 },
        { quark_id: "1795572328477-2222", p1_name: "deshiken", p2_name: "rx", self_player_name: "deshiken", opp_player_name: "rx", self_char_name: "Ken", opp_char_name: "Urien", self_chars: ["Ken"], opp_chars: ["Urien"], perspective: 1, status: "pc_ready", local_status: "ready", byoc_synced: false, round_count: 4, notes_count: 0 },
        { quark_id: "1795572328477-3333", p1_name: "deshiken", p2_name: "hayao", self_player_name: "deshiken", opp_player_name: "hayao", self_char_name: "Ken", opp_char_name: "Hugo", self_chars: ["Ken"], opp_chars: ["Hugo"], perspective: 1, status: "unprocessed", local_status: "unprocessed", byoc_synced: false, round_count: 0, notes_count: 0 },
      ],
    };
  }
  if (path === "/api/remote-jobs" && (!opts.method || opts.method === "GET")) {
    return { ok: true, jobs: [...mockJobs], companion_online: mockCompanionOnline, companion_last_seen: "2026-11-29T12:00:00Z" };
  }
  if (path === "/api/remote-jobs" && opts.method === "POST") {
    const b = JSON.parse(opts.body);
    const created = {
      id: "rjob_ui_" + (mockJobs.length + 1),
      kind: b.kind,
      status: "queued",
      target_username: b.target_username || "",
      quark_id: b.quark_id || null,
      progress_done: 0,
      progress_total: 0,
      message: b.kind === "refresh_history" ? `Fetching Fightcade matches for ${b.target_username}...` : "Queued on PC",
    };
    mockJobs.unshift(created);
    return {
      ok: true,
      companion_online: mockCompanionOnline,
      job: created,
    };
  }
  return { ok: true };
};

(async () => {
  vm.runInContext(`
    state.activeView = "matches";
    state.auth = { authenticated: true, user: { user_id: "u1", discord_username: "Alice", has_companion: true }, has_byoc: true, has_companion: true };
    state.remoteLookupUsername = "deshiken";
  `, ctx);

  await ctx.loadMatches();
  const htmlOnline = elements.matchList.innerHTML;
  const statusOnline = elements.lastRefreshedText.innerHTML;
  const userRowHiddenWhenRemote = elements.matchesUsernameRow.classList.contains("hidden");
  const unprocChipHiddenWhenRemote = elements.chipUnproc.classList.contains("hidden");
  const resetBtnText = elements.btnResetUser.textContent;
  const resetBtnHidden = elements.btnResetUser.classList.contains("hidden");

  // Trigger arbitrary username refresh
  await ctx.refreshFromFightcade(false, "deshiken");
  const htmlWithRefreshBanner = elements.matchList.innerHTML;

  // Trigger process_match on unprocessed card (while PC offline)
  mockCompanionOnline = false;
  await ctx.requestRemoteMatchJob("1795572328477-3333", 1, "process_match");
  const htmlOfflineQueued = elements.matchList.innerHTML;
  const statusOffline = elements.lastRefreshedText.innerHTML;

  // Verify read-only BYOC (no Companion) hides username row
  vm.runInContext(`state.auth.has_companion = false; state.auth.user.has_companion = false;`, ctx);
  ctx._syncMatchesFilterChrome(true, false);
  const userRowHiddenReadOnly = elements.matchesUsernameRow.classList.contains("hidden");

  console.log(JSON.stringify({
    htmlOnline,
    statusOnline,
    userRowHiddenWhenRemote,
    unprocChipHiddenWhenRemote,
    resetBtnText,
    resetBtnHidden,
    htmlWithRefreshBanner,
    htmlOfflineQueued,
    statusOffline,
    userRowHiddenReadOnly,
    toasts,
    apiCalls,
  }));
})().catch(e => { console.error(e); process.exit(1); });
"""
    proc = subprocess.run(
        ["node", "-e", harness, str(WEB_DIR / "js" / "state.js"), str(WEB_DIR / "js" / "matches.js")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ},
        check=False,
        timeout=15,
    )
    assert proc.returncode == 0, f"Node VM harness failed:\n{proc.stderr}"
    out = json.loads(proc.stdout)

    assert out["userRowHiddenWhenRemote"] is False
    assert out["unprocChipHiddenWhenRemote"] is False
    assert out["resetBtnHidden"] is False
    assert out["resetBtnText"] == "← AliceMain"
    assert "● PC Online" in out["statusOnline"]
    assert "Open in Studio →" in out["htmlOnline"]
    assert "☁ Sync from PC" in out["htmlOnline"]
    assert "☁ Process on PC" in out["htmlOnline"]

    # After refreshFromFightcade + process_match
    assert "remote-refresh-banner" in out["htmlWithRefreshBanner"]
    assert "○ PC Offline" in out["statusOffline"]
    assert "PC is off" not in out["statusOffline"]
    assert "Queued on PC..." in out["htmlOfflineQueued"]
    assert out["userRowHiddenReadOnly"] is True

    post_calls = [c for c in out["apiCalls"] if c["method"] == "POST" and c["path"] == "/api/remote-jobs"]
    assert len(post_calls) == 2
    assert post_calls[0]["body"]["kind"] == "refresh_history"
    assert post_calls[0]["body"]["target_username"] == "deshiken"
    assert post_calls[1]["body"]["kind"] == "process_match"
    assert post_calls[1]["body"]["quark_id"] == "1795572328477-3333"

    # Zero em dashes and zero Cloudflare/(R2) vendor jargon in any rendered UI or toast
    all_ui_text = "\n".join(
        [
            out["htmlOnline"],
            out["statusOnline"],
            out["htmlWithRefreshBanner"],
            out["htmlOfflineQueued"],
            out["statusOffline"],
            *out["toasts"],
        ]
    )
    assert "—" not in all_ui_text
    assert "cloudflare" not in all_ui_text.lower()
    assert "(R2)" not in all_ui_text
    assert "PC is off" not in all_ui_text
