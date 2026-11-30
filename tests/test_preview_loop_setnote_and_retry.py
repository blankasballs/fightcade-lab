from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import Any

import fightcade_analysis.match_catalog as mc
from fightcade_analysis.annotations import upsert_set_note
from fightcade_analysis.match_catalog import ProcessingQueue, list_matches


REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_JS_DIR = REPO_ROOT / "src" / "fightcade_analysis" / "web" / "js"


def test_studio_card_preview_loops_cleanly_after_async_blob_resolve() -> None:
    """Verify _tickStudioCardPreview stays alive while paused during async resolveMediaSrc,
    wraps cleanly at endS (both via RAF and backup ontimeupdate), and cleans up on stop."""
    state_js = (WEB_JS_DIR / "state.js").read_text(encoding="utf-8")
    studio_js = (WEB_JS_DIR / "studio.js").read_text(encoding="utf-8")

    harness = r"""
const vm = require("vm");
const fs = require("fs");

const stateSrc = fs.readFileSync(process.env.STATE_JS, "utf8");
const studioSrc = fs.readFileSync(process.env.STUDIO_JS, "utf8");

let nextRafId = 1;
const rafQueue = new Map();
let resolveBlob = null;

const ctx = {
  console,
  Math,
  Number,
  String,
  Boolean,
  Array,
  Object,
  Map,
  Set,
  Promise,
  Date,
  JSON,
  URL,
  URLSearchParams,
  parseFloat,
  parseInt,
  isFinite,
  isNaN,
  setTimeout,
  clearTimeout,
  requestAnimationFrame(cb) {
    const id = nextRafId++;
    rafQueue.set(id, cb);
    return id;
  },
  cancelAnimationFrame(id) {
    rafQueue.delete(id);
  },
  localStorage: {
    getItem() { return null; },
    setItem() {},
    removeItem() {},
  },
  window: {
    addEventListener() {},
    scrollTo() {},
    location: { hash: "", pathname: "/", search: "", origin: "http://localhost:8765" },
  },
  document: {
    getElementById() { return null; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    addEventListener() {},
  },
};
ctx.globalThis = ctx;

vm.createContext(ctx);
vm.runInContext(stateSrc, ctx);
vm.runInContext(studioSrc, ctx);
// Override resolveMediaSrc after state.js defines its own version
ctx.resolveMediaSrc = function resolveMediaSrc(src) {
  return new Promise(res => { resolveBlob = res; });
};

function pumpOneRaf() {
  const entries = [...rafQueue.entries()];
  rafQueue.clear();
  for (const [, cb] of entries) cb();
}

const listeners = new Map();
const fillEl = { style: { width: "0%" } };
const badgeEl = { textContent: "" };
const vid = {
  paused: true,
  ended: false,
  muted: false,
  readyState: 0,
  currentTime: 0,
  src: "",
  ontimeupdate: null,
  dataset: { mediaSrc: "/replays/q1/r01.mp4" },
  getAttribute(name) { return name === "src" ? (this.src || null) : null; },
  load() {},
  play() {
    this.paused = false;
    return Promise.resolve();
  },
  pause() {
    this.paused = true;
  },
  addEventListener(ev, fn) {
    if (!listeners.has(ev)) listeners.set(ev, []);
    listeners.get(ev).push(fn);
  },
  _emit(ev) {
    const fns = listeners.get(ev) || [];
    listeners.set(ev, []);
    for (const fn of fns) fn();
  },
};

const classSet = new Set();
const wrapEl = {
  isConnected: true,
  dataset: { previewId: "m1", startS: "10", endS: "13.5", durLabel: "3.5s" },
  classList: {
    add(...cs) { cs.forEach(c => classSet.add(c)); },
    remove(...cs) { cs.forEach(c => classSet.delete(c)); },
    toggle(c, on) { if (on) classSet.add(c); else classSet.delete(c); },
    contains(c) { return classSet.has(c); },
  },
  querySelector(sel) {
    if (sel === "video") return vid;
    if (sel === ".studio-card-prog-fill") return fillEl;
    if (sel === ".studio-card-preview-badge") return badgeEl;
    return null;
  },
};

(async () => {
  ctx._wrapEl = wrapEl;
  vm.runInContext("_startStudioCardPreview(_wrapEl, true);", ctx);

  // Pump 2 RAF ticks BEFORE async resolveMediaSrc settles (vid is still paused!)
  pumpOneRaf();
  pumpOneRaf();
  const rafAfterPausedTicks = vm.runInContext("_studioCardPreviewRaf", ctx);
  if (rafAfterPausedTicks === null) {
    throw new Error("RAF loop died while video was paused during async media resolution");
  }

  // Now resolve blob URL and fire loadedmetadata -> playNow() starts playback at 10s
  resolveBlob("blob:preview-1");
  await Promise.resolve();
  await Promise.resolve();
  vid.readyState = 2;
  vid._emit("loadedmetadata");
  await Promise.resolve();

  if (vid.paused) throw new Error("Expected video to be playing after loadedmetadata");
  if (vid.currentTime !== 10) throw new Error("Expected start seek to 10s, got " + vid.currentTime);

  // Advance past endS (13.5) and pump 1 RAF tick -> must wrap back to startS (10)
  vid.currentTime = 13.6;
  pumpOneRaf();
  if (vid.currentTime !== 10) {
    throw new Error("Expected RAF to wrap video back to 10s, got " + vid.currentTime);
  }

  // Also verify ended=true wraps back cleanly
  vid.currentTime = 12.0;
  vid.ended = true;
  pumpOneRaf();
  if (vid.currentTime !== 10) {
    throw new Error("Expected RAF to wrap video on vid.ended, got " + vid.currentTime);
  }
  vid.ended = false;

  // Verify backup ontimeupdate guard also wraps back when RAF hasn't fired yet
  if (typeof vid.ontimeupdate !== "function") {
    throw new Error("Expected backup vid.ontimeupdate handler to be attached");
  }
  vid.currentTime = 13.55;
  vid.ontimeupdate();
  if (vid.currentTime !== 10) {
    throw new Error("Expected backup ontimeupdate to wrap video to 10s, got " + vid.currentTime);
  }

  // Stop preview -> must clear ontimeupdate and RAF
  vm.runInContext("_stopStudioCardPreview(_wrapEl, true);", ctx);
  const rafAfterStop = vm.runInContext("_studioCardPreviewRaf", ctx);
  if (vid.ontimeupdate !== null) {
    throw new Error("Expected vid.ontimeupdate to be cleared on stop");
  }
  if (rafAfterStop !== null) {
    throw new Error("Expected _studioCardPreviewRaf to be null on stop");
  }

  console.log("STUDIO_PREVIEW_LOOP_OK");
})().catch(err => {
  console.error(err);
  process.exit(1);
});
"""
    env = {
        "STATE_JS": str(WEB_JS_DIR / "state.js"),
        "STUDIO_JS": str(WEB_JS_DIR / "studio.js"),
    }
    import os

    run_env = dict(os.environ)
    run_env.update(env)
    proc = subprocess.run(
        ["node", "-e", harness],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=run_env,
        timeout=15,
    )
    assert proc.returncode == 0, f"Node harness failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "STUDIO_PREVIEW_LOOP_OK" in proc.stdout
    assert state_js and studio_js


def test_list_matches_preserves_untruncated_set_note_preview(tmp_path: Path) -> None:
    """list_matches() must return the full trimmed set note without 100-char truncation."""
    qid = "1795999000001-1234"
    (tmp_path / "config.json").write_text(
        json.dumps({"fightcade_username": "Blankas_Balls"}),
        encoding="utf-8",
    )
    replay_dir = tmp_path / "replays" / qid
    replay_dir.mkdir(parents=True)
    (replay_dir / "manifest.json").write_text(
        json.dumps(
            {
                "version": 3,
                "quark_id": qid,
                "perspective": 1,
                "date": 1795999000001,
                "p1": {"side": 1, "name": "Blankas_Balls", "rank_letter": "B", "char_name": "Makoto", "chars": ["Makoto"]},
                "p2": {"side": 2, "name": "OpponentOne", "rank_letter": "A", "char_name": "Ken", "chars": ["Ken"]},
                "round_count": 1,
                "rounds": [{"round_id": 1, "filename": "r01.mp4", "p1_char_name": "Makoto", "p2_char_name": "Ken"}],
            }
        ),
        encoding="utf-8",
    )
    (replay_dir / "r01.mp4").write_bytes(b"\x00" * 2048)

    long_note = (
        "Long set takeaway about neutral spacing against Ken: stop walking back into the corner after blocked cr.MK, "
        "buffer SA2 against raw step kick at mid-range, delay tech more often on wakeup instead of mash parry, "
        "and punish whiffed shoryuken with full dash-in karakusa combo."
    )
    assert len(long_note) > 250
    upsert_set_note(qid, note=f"  {long_note}  ", owner="Blankas_Balls", data_dir=tmp_path)

    res = list_matches(username="Blankas_Balls", data_dir=tmp_path)
    row = next(m for m in res["matches"] if m["quark_id"] == qid)
    assert row["has_set_note"] is True
    assert row["set_note_preview"] == long_note
    assert len(row["set_note_preview"]) == len(long_note)


def _write_placeholder_replay(data_dir: Path, qid: str) -> Path:
    replay_dir = data_dir / "replays" / qid
    replay_dir.mkdir(parents=True, exist_ok=True)
    mf_path = replay_dir / "manifest.json"
    mf_path.write_text(
        json.dumps(
            {
                "version": 3,
                "quark_id": qid,
                "perspective": 1,
                "in_progress": False,
                "p1": {"side": 1, "name": "P1", "rank_letter": "", "char_name": "Makoto", "chars": ["Makoto"]},
                "p2": {"side": 2, "name": "P2", "rank_letter": "", "char_name": "Chun-Li", "chars": ["Chun-Li"]},
                "round_count": 1,
                "rounds": [{"round_id": 1, "filename": "r01.mp4", "p1_char_name": "Makoto", "p2_char_name": "Chun-Li"}],
            }
        ),
        encoding="utf-8",
    )
    (replay_dir / "r01.mp4").write_bytes(b"\x00" * 2048)
    # Create dummy telemetry + cached round so _run_job skips scan_fn and hits single_pass_mf path
    tel_dir = data_dir / "telemetry"
    tel_dir.mkdir(parents=True, exist_ok=True)
    (tel_dir / f"3s_{qid}_test.parquet").write_bytes(b"PAR1")
    cache_dir = data_dir / "replay_cache" / qid
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "round_01.fs").write_bytes(b"FS")
    return mf_path


def test_processing_queue_delayed_post_match_handle_retry_patches_manifest_and_resyncs(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    """When Fightcade hasn't indexed a newly finished live_watcher match yet,
    ProcessingQueue schedules one delayed retry that patches manifest.json and re-triggers BYOC + catalog push."""
    qid = "1795999111222-3344"
    (tmp_path / "config.json").write_text(
        json.dumps({"fightcade_username": "Blankas_Balls"}),
        encoding="utf-8",
    )
    mf_path = _write_placeholder_replay(tmp_path, qid)

    refresh_calls: list[dict[str, Any]] = []

    def fake_refresh_match_history(
        username: str,
        *,
        page_size: int = 15,
        max_pages: int = 1,
        data_dir: Path = tmp_path,
        cooldown_seconds: float = 0.0,
    ) -> dict[str, Any]:
        refresh_calls.append(
            {
                "username": username,
                "page_size": page_size,
                "max_pages": max_pages,
                "cooldown_seconds": cooldown_seconds,
            }
        )
        # Call #1: Fightcade hasn't indexed this quark_id yet -> history has no matching entry
        if len(refresh_calls) == 1:
            return {"ok": True}
        # Call #2 (delayed retry): Fightcade now returns the real handles/ranks/scores!
        hist_path = data_dir / "match_history_Blankas_Balls.json"
        hist_path.write_text(
            json.dumps(
                {
                    "username": "Blankas_Balls",
                    "summaries": [
                        {
                            "quarkid": qid,
                            "date": 1795999111222,
                            "p1_name": "Blankas_Balls",
                            "p2_name": "RealOpponent",
                            "p1_rank": 4,
                            "p2_rank": 5,
                            "p1_score": 3,
                            "p2_score": 1,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        return {"ok": True}

    monkeypatch.setattr(mc, "refresh_match_history", fake_refresh_match_history)

    byoc_calls: list[str] = []
    catalog_calls: list[str] = []

    pq = ProcessingQueue(
        data_dir=tmp_path,
        scan_fn=lambda *a, **k: None,
        render_fn=lambda *a, **k: {"round_count": 1},
        is_live_match_fn=lambda: False,
        delayed_meta_retry_s=0.05,
    )
    monkeypatch.setattr(pq, "_trigger_byoc_auto_sync", lambda q: byoc_calls.append(q))
    monkeypatch.setattr(pq, "_trigger_catalog_snapshot_push", lambda u: catalog_calls.append(u))

    try:
        pq.enqueue(qid, perspective=1, source="live_watcher")
        # Wait up to 2.0s for initial job + delayed timer to fire and patch manifest.json
        deadline = time.monotonic() + 2.0
        patched_doc: dict[str, Any] = {}
        while time.monotonic() < deadline:
            patched_doc = json.loads(mf_path.read_text(encoding="utf-8"))
            if patched_doc.get("p1", {}).get("name") == "Blankas_Balls":
                break
            time.sleep(0.02)

        assert patched_doc["p1"]["name"] == "Blankas_Balls"
        assert patched_doc["p2"]["name"] == "RealOpponent"
        assert patched_doc["p1"]["rank_letter"] == "B"
        assert patched_doc["p2"]["rank_letter"] == "A"
        assert len(refresh_calls) == 2
        assert refresh_calls[1]["page_size"] == 5
        assert refresh_calls[1]["max_pages"] == 1
        assert refresh_calls[1]["cooldown_seconds"] == 10.0

        # Wait briefly for post-patch sync triggers in timer callback to finish
        sync_deadline = time.monotonic() + 1.0
        while time.monotonic() < sync_deadline and (len(byoc_calls) < 2 or len(catalog_calls) < 2):
            time.sleep(0.02)
        assert byoc_calls == [qid, qid]
        assert catalog_calls == ["Blankas_Balls", "Blankas_Balls"]
    finally:
        pq.stop()


def test_processing_queue_skips_delayed_retry_when_names_already_resolved(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    """When Fightcade already has real names on the initial refresh, no delayed timer is scheduled."""
    qid = "1795999222333-5566"
    (tmp_path / "config.json").write_text(
        json.dumps({"fightcade_username": "Blankas_Balls"}),
        encoding="utf-8",
    )
    mf_path = _write_placeholder_replay(tmp_path, qid)

    refresh_calls = 0

    def fake_refresh_match_history(
        username: str,
        *,
        page_size: int = 15,
        max_pages: int = 1,
        data_dir: Path = tmp_path,
        cooldown_seconds: float = 0.0,
    ) -> dict[str, Any]:
        nonlocal refresh_calls
        refresh_calls += 1
        hist_path = data_dir / "match_history_Blankas_Balls.json"
        hist_path.write_text(
            json.dumps(
                {
                    "username": "Blankas_Balls",
                    "summaries": [
                        {
                            "quarkid": qid,
                            "date": 1795999222333,
                            "p1_name": "Blankas_Balls",
                            "p2_name": "InstantOpp",
                            "p1_rank": 4,
                            "p2_rank": 4,
                            "p1_score": 2,
                            "p2_score": 0,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        return {"ok": True}

    monkeypatch.setattr(mc, "refresh_match_history", fake_refresh_match_history)

    byoc_calls: list[str] = []
    catalog_calls: list[str] = []
    pq = ProcessingQueue(
        data_dir=tmp_path,
        scan_fn=lambda *a, **k: None,
        render_fn=lambda *a, **k: {"round_count": 1},
        is_live_match_fn=lambda: False,
        delayed_meta_retry_s=0.05,
    )
    monkeypatch.setattr(pq, "_trigger_byoc_auto_sync", lambda q: byoc_calls.append(q))
    monkeypatch.setattr(pq, "_trigger_catalog_snapshot_push", lambda u: catalog_calls.append(u))

    try:
        pq.enqueue(qid, perspective=1, source="live_watcher")
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            doc = json.loads(mf_path.read_text(encoding="utf-8"))
            if doc.get("p2", {}).get("name") == "InstantOpp":
                break
            time.sleep(0.02)

        # Wait well past delayed_meta_retry_s (0.05s) to prove no second refresh fires
        time.sleep(0.2)
        assert refresh_calls == 1
        assert byoc_calls == [qid]
        assert catalog_calls == ["Blankas_Balls"]
    finally:
        pq.stop()
