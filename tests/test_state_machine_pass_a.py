"""Unit tests for State Machine Stabilization Pass A (Decisions 1, 2, 4, 6, 7, 9)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import threading
import time
from typing import Any
from urllib.parse import urlsplit

import pytest
import requests

from fightcade_analysis import byoc_r2
from fightcade_analysis.companion_bridge import complete_pairing, issue_pairing_code
from fightcade_analysis.round_renderer import get_protected_replay_quark_ids
from fightcade_analysis.select_queue import LiveMatchWatcher
from fightcade_analysis.server import create_server
from fightcade_analysis.takeover_responses import TakeoverExportWatcher
from fightcade_analysis.uri_scheme import build_takeover_uri, dispatch_companion_uri, parse_companion_uri

ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = ROOT / "src" / "fightcade_analysis" / "web"
STATE_JS = WEB_DIR / "js" / "state.js"
OVERLAYS_JS = WEB_DIR / "js" / "overlays.js"
STUDIO_JS = WEB_DIR / "js" / "studio.js"
HOME_JS = WEB_DIR / "js" / "home.js"
STATUS_POP_JS = WEB_DIR / "js" / "status_popover.js"
PLAYLISTS_JS = WEB_DIR / "js" / "playlists.js"
APP_JS = WEB_DIR / "js" / "app.js"


def _run_node(script: str) -> dict:
    proc = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, f"node failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip())


def test_create_server_wires_tray_watchers_and_paused_netplay_detection(tmp_path: Path):
    srv = create_server(
        host="127.0.0.1",
        port=0,
        data_dir=tmp_path,
        auto_refresh_index=False,
        watch_matches=True,
        auto_mobile_render=True,
    )
    try:
        assert isinstance(srv.fc_response_watcher, TakeoverExportWatcher)
        assert srv.fc_response_watcher._thread is not None and srv.fc_response_watcher._thread.is_alive()
        assert srv.fc_processing_queue is not None
        assert srv.fc_processing_queue._thread is not None and srv.fc_processing_queue._thread.is_alive()
        assert srv.fc_watcher._on_match_scanned is not None
        assert srv.fc_watcher._thread is not None and srv.fc_watcher._thread.is_alive()
    finally:
        srv.server_close()

    # After server_close(), owned workers must stop cleanly
    assert srv.fc_watcher._stop_evt.is_set()
    assert srv.fc_response_watcher._stop_evt.is_set()
    assert srv.fc_processing_queue._stop_evt.is_set()

    # LiveMatchWatcher paused still tracks active matches for is_in_match() without auto-scanning
    live_matches: list[dict[str, Any]] = [
        {"pid": 4242, "quark_id": "1795443936010-2584", "player": 1, "game_id": "sfiii3nr1"}
    ]
    scanned: list[str] = []
    watcher = LiveMatchWatcher(
        data_dir=tmp_path,
        list_matches_fn=lambda: list(live_matches),
        scan_fn=lambda qid, **kw: scanned.append(qid) or {"marks_found": 0, "elapsed_s": 0.1},
        min_match_seconds=0.0,
        post_exit_delay=0.0,
    )
    watcher.set_paused(True)
    finished_while_live = watcher._poll_once()
    assert finished_while_live == []
    assert watcher.is_in_match() is True
    assert watcher.status()["phase"] == "paused"

    # Match ends while paused -> is_in_match() returns False, zero auto-scan triggered
    live_matches.clear()
    finished_after_end = watcher._poll_once()
    assert finished_after_end == []
    assert watcher.is_in_match() is False
    assert watcher.status()["phase"] == "paused"
    assert scanned == []


def test_server_cross_origin_share_exports_queue_status_and_byoc_delete_remote(tmp_path: Path, monkeypatch):
    share_dir = tmp_path / "share_exports" / "exp_1"
    share_dir.mkdir(parents=True, exist_ok=True)
    (share_dir / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")

    issued = issue_pairing_code(tmp_path)
    paired = complete_pairing(issued["code"], origin="https://fightcadelab.com", data_dir=tmp_path)
    tok = paired["token"]

    recorded_delete_remote: list[bool] = []

    def _fake_disconnect(*, data_dir: Path, delete_remote: bool = False, session=None):
        recorded_delete_remote.append(bool(delete_remote))
        return {"connected": False, "deleted_remote_objects": 2 if delete_remote else 0}

    monkeypatch.setattr("fightcade_analysis.server.disconnect_byoc", _fake_disconnect)

    srv = create_server(host="127.0.0.1", port=0, data_dir=tmp_path, auto_refresh_index=False, watch_matches=False)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        origin_hdr = {"Origin": "https://fightcadelab.com"}
        auth_hdr = {**origin_hdr, "X-Fightcade-Lab-Token": tok}

        # /share_exports/* requires token cross-origin
        r_no_tok = requests.get(f"{base}/share_exports/exp_1/clip.mp4", headers=origin_hdr, timeout=4)
        assert r_no_tok.status_code == 401
        r_ok = requests.get(f"{base}/share_exports/exp_1/clip.mp4", headers=auth_hdr, timeout=4)
        assert r_ok.status_code == 200
        assert r_ok.headers.get("Access-Control-Allow-Origin") == "https://fightcadelab.com"

        # /api/queue/status is allowlisted cross-origin with token + JSON content-type
        r_q_no_tok = requests.post(
            f"{base}/api/queue/status",
            json={"id": "missing_item", "status": "dismissed"},
            headers=origin_hdr,
            timeout=4,
        )
        assert r_q_no_tok.status_code == 401
        r_q_auth = requests.post(
            f"{base}/api/queue/status",
            json={"id": "missing_item", "status": "dismissed"},
            headers=auth_hdr,
            timeout=4,
        )
        assert r_q_auth.status_code != 403 and r_q_auth.status_code != 401

        # DELETE /api/byoc/config?delete_remote=1 forwards delete_remote=True
        r_del_false = requests.delete(f"{base}/api/byoc/config", headers=auth_hdr, timeout=4)
        assert r_del_false.status_code == 200
        r_del_true = requests.delete(f"{base}/api/byoc/config?delete_remote=1", headers=auth_hdr, timeout=4)
        assert r_del_true.status_code == 200
        assert recorded_delete_remote == [False, True]
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=2)


def test_byoc_eviction_protects_annotated_and_response_sets_and_disconnect_delete_remote(tmp_path: Path, monkeypatch):
    # Mark qid_prot as protected via takeover_responses.jsonl
    sel_dir = tmp_path / "selections"
    sel_dir.mkdir(parents=True, exist_ok=True)
    (sel_dir / "takeover_responses.jsonl").write_text(
        json.dumps({"id": "resp_1", "quark_id": "1795443936010-1111"}) + "\n",
        encoding="utf-8",
    )
    assert "1795443936010-1111" in get_protected_replay_quark_ids(tmp_path)

    # Seed BYOC config with a tiny rolling cap (0.00001 GB = 10,000 bytes) and 2 already-synced sets
    cfg = {
        "account_id": "0123456789abcdef0123456789abcdef",
        "bucket_name": "my-3s-replays",
        "access_key_id": "AKIA_WRITE",
        "secret_access_key": "SECRET_WRITE",
        "cap_gb": 0.00001,  # 10,000 bytes
        "auto_sync": True,
        "synced_matches": {
            "1795443936010-1111": {
                "played_at": 1000,
                "synced_at": "2026-11-28T00:00:00Z",
                "total_bytes": 6000,
                "keys": ["replays/1795443936010-1111/r01.mp4"],
            },
            "1795443936010-2222": {
                "played_at": 2000,
                "synced_at": "2026-11-28T00:01:00Z",
                "total_bytes": 5000,
                "keys": ["replays/1795443936010-2222/r01.mp4"],
            },
        },
    }
    byoc_r2.save_byoc_config(cfg, data_dir=tmp_path)

    # Create local rendered match qid_new (3,000 bytes -> 6000+5000+3000 > 10000, so qid_2222 MUST be evicted while older qid_1111 stays!)
    new_qid = "1795443936010-3333"
    rep_dir = tmp_path / "replays" / new_qid
    rep_dir.mkdir(parents=True, exist_ok=True)
    (rep_dir / "r01.mp4").write_bytes(b"M" * 3000)
    (rep_dir / "manifest.json").write_text(
        json.dumps({"version": 3, "quark_id": new_qid, "perspective": 1, "rounds": [{"round_id": 1, "filename": "r01.mp4"}]}),
        encoding="utf-8",
    )

    deleted_r2_keys: list[str] = []
    cloud_calls: list[tuple[str, str]] = []

    monkeypatch.setattr(byoc_r2, "get_cloud_token", lambda _d: "cloud_tok_test")
    monkeypatch.setattr(byoc_r2, "delete_object", lambda _cfg, key, session=None: deleted_r2_keys.append(key))
    monkeypatch.setattr(byoc_r2, "put_object", lambda _cfg, key, src, ctype, content_encoding=None, session=None: None)
    monkeypatch.setattr(
        byoc_r2,
        "_cloud_request",
        lambda method, path, **kw: cloud_calls.append((method, path)) or {"ok": True},
    )

    res = byoc_r2.sync_match_to_byoc(new_qid, data_dir=tmp_path)
    assert res["evicted"] == ["1795443936010-2222"]
    assert "replays/1795443936010-2222/r01.mp4" in deleted_r2_keys
    assert "replays/1795443936010-1111/r01.mp4" not in deleted_r2_keys

    # Now protect qid_new as well -> bucket has 9,000 protected bytes; uploading a 3,000-byte set MUST raise calm ByocError without deleting protected sets!
    (sel_dir / "annotations.jsonl").write_text(
        json.dumps({"id": "ann_1", "quark_id": new_qid, "note": "Keep me"}) + "\n",
        encoding="utf-8",
    )
    fourth_qid = "1795443936010-4444"
    rep4 = tmp_path / "replays" / fourth_qid
    rep4.mkdir(parents=True, exist_ok=True)
    (rep4 / "r01.mp4").write_bytes(b"N" * 3000)
    (rep4 / "manifest.json").write_text(
        json.dumps({"version": 3, "quark_id": fourth_qid, "perspective": 1, "rounds": [{"round_id": 1, "filename": "r01.mp4"}]}),
        encoding="utf-8",
    )
    deleted_r2_keys.clear()
    with pytest.raises(byoc_r2.ByocError) as exc_info:
        byoc_r2.sync_match_to_byoc(fourth_qid, data_dir=tmp_path)
    err_msg = str(exc_info.value)
    assert "protected" in err_msg.lower()
    assert "cloudflare" not in err_msg.lower()
    assert "—" not in err_msg
    assert deleted_r2_keys == []

    # disconnect_byoc(delete_remote=True) deletes all tracked remote objects before clearing local config
    disc = byoc_r2.disconnect_byoc(data_dir=tmp_path, delete_remote=True)
    assert disc["connected"] is False
    assert disc["deleted_remote_objects"] == 2
    assert set(deleted_r2_keys) == {
        "replays/1795443936010-1111/r01.mp4",
        f"replays/{new_qid}/r01.mp4",
    }
    assert ("DELETE", "/api/byoc/config") in cloud_calls


def test_uri_scheme_parent_moment_id_and_offline_pair_spawns_companion(tmp_path: Path):
    uri = build_takeover_uri(
        quark_id="1795443936010-2584",
        frame=16938,
        round_id=2,
        start_gf=16800,
        end_gf=17100,
        player=1,
        parent_moment_id="mom_parent_42",
    )
    assert "parent_moment_id=mom_parent_42" in uri
    parsed = parse_companion_uri(uri)
    assert parsed["action"] == "takeover"
    assert parsed["payload"]["parent_moment_id"] == "mom_parent_42"

    # Offline fightcadelab://pair spawns the Companion and retries pair-start instead of dropping an ephemeral code
    attempts = {"count": 0}
    spawned: list[dict[str, Any]] = []
    opened: list[str] = []

    class _Resp:
        def __init__(self, status_code: int, body: dict[str, Any]):
            self.status_code = status_code
            self._body = body

        def json(self):
            return self._body

    def _fake_post(url: str, **kwargs):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise requests.ConnectionError("Connection refused")
        return _Resp(200, {"ok": True, "pair_url": "https://fightcadelab.com/pair?code=live_code_99"})

    res = dispatch_companion_uri(
        "fightcadelab://pair",
        data_dir=tmp_path,
        post_fn=_fake_post,
        open_browser_fn=lambda u: opened.append(u),
        spawn_companion_fn=lambda **kw: spawned.append(kw),
        spawn_wait_seconds=1.0,
        spawn_poll_interval=0.01,
    )
    assert res["ok"] is True
    assert res["dispatched_via"] == "spawned_companion"
    assert len(spawned) == 1
    assert opened == ["https://fightcadelab.com/pair?code=live_code_99"]


def test_frontend_bound_parity_disconnect_stale_token_delete_account_presigned_refresh_and_modal_stack():
    # Static check: no duplicate pairLocalCompanionWithBrowser in home.js
    home_src = HOME_JS.read_text(encoding="utf-8")
    assert "function pairLocalCompanionWithBrowser" not in home_src

    script = f"""
const fs = require("fs");
const vm = require("vm");

const store = Object.create(null);
const fetchLog = [];
const revokedBlobs = [];
const createdDownloads = [];
const toasts = [];
let blobSeq = 0;
let networkDown = false;
let manifestFetchCount = 0;

const historyStack = [{{ state: {{ fcApp: true, depth: 0 }}, url: "/#home" }}];
let historyIdx = 0;
const winListeners = Object.create(null);

const loc = {{ pathname: "/", search: "", hash: "#home", origin: "https://fightcadelab.com", href: "https://fightcadelab.com/#home" }};

function dispatchWin(evName, evObj) {{
  for (const fn of (winListeners[evName] || [])) fn(evObj);
}}

const historyObj = {{
  pushState(st, _t, url) {{
    historyStack.splice(historyIdx + 1);
    historyStack.push({{ state: st ? JSON.parse(JSON.stringify(st)) : null, url: String(url) }});
    historyIdx = historyStack.length - 1;
  }},
  replaceState(st, _t, url) {{
    historyStack[historyIdx] = {{ state: st ? JSON.parse(JSON.stringify(st)) : null, url: String(url) }};
  }},
  back() {{
    if (historyIdx <= 0) return;
    historyIdx--;
    const entry = historyStack[historyIdx];
    dispatchWin("popstate", {{ state: entry.state }});
  }},
}};

const elements = Object.create(null);
function makeEl(id) {{
  if (!elements[id]) {{
    const hiddenInit = ["shareBundleModal", "byocModal", "watchModal", "termsModal", "companionModal", "statusPopover", "jobBannerWatchBtn"].includes(id);
    elements[id] = {{
      id,
      innerHTML: "",
      textContent: "",
      value: "",
      checked: false,
      disabled: false,
      paused: true,
      currentTime: 0,
      readyState: 1,
      src: "",
      style: {{}},
      dataset: {{}},
      width: 768,
      height: 576,
      _listeners: {{}},
      classList: {{
        _set: new Set(hiddenInit ? ["hidden"] : []),
        add(...cs) {{ cs.forEach(c => this._set.add(c)); }},
        remove(...cs) {{ cs.forEach(c => this._set.delete(c)); }},
        toggle(c, f) {{ if (f === undefined) {{ this._set.has(c) ? this._set.delete(c) : this._set.add(c); }} else if (f) this._set.add(c); else this._set.delete(c); }},
        contains(c) {{ return this._set.has(c); }},
      }},
      setAttribute() {{}},
      getAttribute() {{ return null; }},
      removeAttribute() {{}},
      addEventListener(ev, fn) {{
        if (!this._listeners[ev]) this._listeners[ev] = [];
        this._listeners[ev].push(fn);
      }},
      pause() {{ this.paused = true; }},
      load() {{}},
      play() {{ this.paused = false; return Promise.resolve(); }},
      focus() {{}},
      getContext() {{ return {{ clearRect() {{}}, fillRect() {{}}, beginPath() {{}}, moveTo() {{}}, lineTo() {{}}, stroke() {{}}, fill() {{}} }}; }},
      querySelector: () => null,
      querySelectorAll: () => [],
      getBoundingClientRect: () => ({{ left: 0, top: 0, right: 200, bottom: 40, width: 200, height: 40 }}),
    }};
  }}
  return elements[id];
}}

const sandbox = {{
  console,
  navigator: {{ userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126", maxTouchPoints: 0 }},
  window: {{
    innerWidth: 1200,
    innerHeight: 800,
    __FC_BOOTSTRAP__: {{ mode: "hosted_web", companionBase: "http://127.0.0.1:8765" }},
    location: loc,
    history: historyObj,
    addEventListener(ev, fn) {{
      if (!winListeners[ev]) winListeners[ev] = [];
      winListeners[ev].push(fn);
    }},
    scrollTo: () => {{}},
    matchMedia: () => ({{ matches: false }}),
  }},
  history: historyObj,
  confirm: () => true,
  document: {{
    title: "",
    hidden: false,
    documentElement: {{ clientWidth: 1200, clientHeight: 800, getAttribute: () => "dark", setAttribute() {{}}, classList: {{ toggle() {{}} }} }},
    body: {{
      classList: {{ toggle() {{}} }},
      appendChild(el) {{ createdDownloads.push({{ href: el.href, download: el.download }}); }},
      removeChild() {{}},
    }},
    createElement: (tag) => ({{ tag, href: "", download: "", rel: "", click() {{}} }}),
    getElementById: (id) => makeEl(id),
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {{}},
  }},
  HTMLVideoElement: {{ prototype: {{}} }},
  localStorage: {{
    getItem: (k) => (k in store ? store[k] : null),
    setItem: (k, v) => {{ store[k] = String(v); }},
    removeItem: (k) => {{ delete store[k]; }},
  }},
  URL: {{
    createObjectURL: () => `blob:https://fightcadelab.com/b-${{++blobSeq}}`,
    revokeObjectURL: (u) => {{ revokedBlobs.push(String(u)); }},
  }},
  fetch: async (url, opts) => {{
    const u = String(url);
    fetchLog.push({{ url: u, method: (opts && opts.method) || "GET", headers: (opts && opts.headers) || {{}} }});
    if (networkDown && u.startsWith("http://127.0.0.1:8765")) {{
      throw new TypeError("Failed to fetch");
    }}
    if (u.includes("/share_exports/")) {{
      return {{ ok: true, status: 200, blob: async () => ({{ size: 64 }}) }};
    }}
    if (u.includes("/api/jobs")) {{
      return {{ ok: true, status: 200, json: async () => ({{ ok: true, watcher: {{ phase: "idle", running: true }}, jobs: [] }}) }};
    }}
    if (u.includes("/api/share/publish")) {{
      return {{ ok: true, status: 200, json: async () => ({{ ok: true, cloud_moment_id: "cm_1", cloud_share_url: "https://fightcadelab.com/m/s_1", cloud_visibility: "unlisted" }}) }};
    }}
    if (u.includes("/api/share/prepare")) {{
      return {{ ok: true, status: 200, json: async () => ({{ ok: true, artifacts: {{ clip: {{ url: "/share_exports/exp_1/clip.mp4" }} }} }}) }};
    }}
    if (u.includes("/api/replays/q_mob/manifest")) {{
      manifestFetchCount++;
      return {{
        ok: true,
        status: 200,
        json: async () => ({{
          ok: true,
          manifest: {{
            quark_id: "q_mob",
            perspective: 1,
            rounds: [{{
              round_id: 1,
              match_id: 1,
              start_gf: 100,
              end_gf: 400,
              frame_count: 300,
              fps: 60,
              video_url: `https://r2.example/q_mob/r01.mp4?v=${{manifestFetchCount}}`,
              overlay_url: `https://r2.example/q_mob/r01_ov.json?v=${{manifestFetchCount}}`,
              hp_curve: [],
              markers: [],
            }}],
          }},
        }}),
      }};
    }}
    if (u === "https://r2.example/q_mob/r01_ov.json?v=0") {{
      return {{ ok: false, status: 403 }};
    }}
    if (u === "https://r2.example/q_mob/r01_ov.json?v=1") {{
      return {{ ok: true, status: 200, headers: {{ get: () => "application/json" }}, json: async () => ({{ version: 1, frames: [] }}) }};
    }}
    return {{ ok: true, status: 200, json: async () => ({{ ok: true }}) }};
  }},
  Date, Intl, Set, Map, Math, Number, String, Array, Object, Boolean, JSON, Promise, URLSearchParams, encodeURIComponent, decodeURIComponent,
  setInterval: () => 1, clearInterval: () => {{}}, setTimeout: () => 0, clearTimeout: () => {{}},
  requestAnimationFrame: (fn) => fn(), cancelAnimationFrame: () => {{}},
  _elements: elements, _fetchLog: fetchLog, _revokedBlobs: revokedBlobs, _createdDownloads: createdDownloads, _toasts: toasts, _historyStack: historyStack, _setNetDown: (v) => {{ networkDown = v; }},
}};
sandbox.window.document = sandbox.document;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync({json.dumps(str(STATE_JS))}, "utf8"), sandbox);
vm.runInContext(fs.readFileSync({json.dumps(str(OVERLAYS_JS))}, "utf8"), sandbox);
vm.runInContext(fs.readFileSync({json.dumps(str(STATUS_POP_JS))}, "utf8"), sandbox);
vm.runInContext(fs.readFileSync({json.dumps(str(HOME_JS))}, "utf8"), sandbox);
vm.runInContext(fs.readFileSync({json.dumps(str(PLAYLISTS_JS))}, "utf8"), sandbox);
vm.runInContext(fs.readFileSync({json.dumps(str(STUDIO_JS))}, "utf8"), sandbox);
const appSrc = fs.readFileSync({json.dumps(str(APP_JS))}, "utf8").replace(/initApp\\(\\);\\s*$/, "");
vm.runInContext(appSrc, sandbox);
vm.runInContext(`
  toast = (m) => {{ _toasts.push(String(m)); }};
  loadHomeWorkbench = async () => {{}};
  loadMatches = async () => {{}};
  loadHubNotes = async () => {{}};
  loadPlaylists = async () => {{}};
`, sandbox);

(async () => {{
  const out = await vm.runInContext(`(async () => {{
    // 1. parent_moment_id in buildTakeoverUri
    const tkUri = buildTakeoverUri({{ quark_id: "q1", frame: 100, parent_moment_id: "mom_7" }});

    // 2. Hosted bound parity: pollJobs + _postShareJson + downloadShareMomentMp4
    state.auth = {{ authenticated: true, user: {{ user_id: "u1", discord_username: "Alice" }}, has_byoc: false, has_companion: true }};
    state.companionConnected = true;
    state.companionAccountMismatch = false;
    setCompanionToken("fcl_tok_live");

    await pollJobs();
    const shareRes = await _postShareJson("/api/share/publish", {{ moment_id: "m1" }});
    state.shareModal = {{ item: {{ quark_id: "q1", round_id: 1, start_gf: 100, end_gf: 280 }}, downloading: false, error: "" }};
    await downloadShareMomentMp4();

    // 3. Hosted pairLocalCompanionWithBrowser uses fightcadelab://pair
    const pairCall = await pairLocalCompanionWithBrowser();

    // 4. Network drop degrades bound state cleanly
    _setNetDown(true);
    let caughtNetErr = false;
    try {{ await api("/api/jobs"); }} catch (_) {{ caughtNetErr = true; }}
    const boundAfterDrop = isCompanionBound();
    _setNetDown(false);

    // 5. Stale token banner in statusPopover + Home
    state.companionTokenStale = true;
    state.homeData = {{ latest_match: null, recent_matches: [], focus_goals: {{ active: [], graduated_count: 0, max_active: 3 }}, playlists: [], pulse: {{ notes_total: 0, matchups_count: 0 }} }};
    updateStatusPillUi();
    const stalePillText = _elements["statusPillText"].textContent;
    const stalePopHtml = buildStatusPopoverHtml();
    renderHomeWorkbench();
    const staleHomeHtml = _elements["homeContent"].innerHTML;

    // 6. deleteMyAccount unpairs local Companion, deletes cloud account, clears token & state
    state.companionTokenStale = false;
    state.companionConnected = true;
    setCompanionToken("fcl_tok_del");
    state.matches = [{{ quark_id: "q1" }}];
    state.hubNotes = [{{ id: "n1" }}];
    await deleteMyAccount();
    const tokenAfterDelete = getCompanionToken();
    const matchesAfterDelete = state.matches.length;

    // 7. Hosted cloud Studio overlay 403 -> automatic presigned manifest refresh
    state.auth = {{ authenticated: true, user: {{ user_id: "u1", discord_username: "Alice" }}, has_byoc: true, has_companion: true }};
    state.activeView = "studio";
    state.activeManifest = {{
      quark_id: "q_mob",
      perspective: 1,
      rounds: [{{ round_id: 1, match_id: 1, start_gf: 100, end_gf: 400, frame_count: 300, fps: 60, video_url: "https://r2.example/q_mob/r01.mp4?v=0", overlay_url: "https://r2.example/q_mob/r01_ov.json?v=0", hp_curve: [], markers: [] }}],
    }};
    state.activeRoundIdx = 0;
    state.manifestFetchedAt = Date.now() - (13 * 60 * 1000);
    await loadRoundOverlay(curRound());
    const refreshedVideoUrl = curRound().video_url;

    // 8. Unified _modalStack Back handling (watch -> share stacked, Back pops share then watch, also closes statusPopover)
    state.activeView = "notes";
    openTermsModal();
    openByocModal();
    const stackDepthBoth = state._modalStack.length;
    window.history.back(); // pops byoc only
    const byocClosedAfterFirstBack = _elements["byocModal"].classList.contains("hidden");
    const termsStillOpenAfterFirstBack = !_elements["termsModal"].classList.contains("hidden");
    window.history.back(); // pops terms
    const termsClosedAfterSecondBack = _elements["termsModal"].classList.contains("hidden");

    return {{
      tkUri,
      shareOk: Boolean(shareRes && shareRes.ok),
      pairCall,
      caughtNetErr,
      boundAfterDrop,
      stalePillText,
      stalePopHtml,
      staleHomeHtml,
      tokenAfterDelete,
      matchesAfterDelete,
      refreshedVideoUrl,
      stackDepthBoth,
      byocClosedAfterFirstBack,
      termsStillOpenAfterFirstBack,
      termsClosedAfterSecondBack,
      jobsFetch: _fetchLog.find(f => f.url.includes("/api/jobs")),
      shareFetch: _fetchLog.find(f => f.url.includes("/api/share/publish")),
      shareExportFetch: _fetchLog.find(f => f.url.includes("/share_exports/")),
      unpairFetch: _fetchLog.find(f => f.url.includes("/api/companion/unpair")),
      deleteAccountFetch: _fetchLog.find(f => f.url.includes("/api/account") && f.method === "DELETE"),
      createdDownloads: _createdDownloads,
      toasts: _toasts,
    }};
  }})()`, sandbox);
  console.log(JSON.stringify(out));
}})();
"""
    res = _run_node(script)
    assert "parent_moment_id=mom_7" in res["tkUri"]
    assert res["jobsFetch"]["url"] == "http://127.0.0.1:8765/api/jobs"
    assert res["jobsFetch"]["headers"]["X-Fightcade-Lab-Token"] == "fcl_tok_live"
    assert res["shareOk"] is True
    assert res["shareFetch"]["url"] == "http://127.0.0.1:8765/api/share/publish"
    assert res["shareFetch"]["headers"]["X-Fightcade-Lab-Token"] == "fcl_tok_live"
    assert res["shareExportFetch"]["url"] == "http://127.0.0.1:8765/share_exports/exp_1/clip.mp4"
    assert res["shareExportFetch"]["headers"]["X-Fightcade-Lab-Token"] == "fcl_tok_live"
    assert res["createdDownloads"][0]["href"].startswith("blob:")
    assert res["pairCall"]["launched_uri"] == "fightcadelab://pair"
    assert res["caughtNetErr"] is True
    assert res["boundAfterDrop"] is False
    assert "Local Companion disconnected. Showing cloud view." in res["toasts"]
    assert res["stalePillText"] == "Reconnect Needed"
    assert "Reconnect Needed" in res["stalePopHtml"]
    assert 'href="fightcadelab://pair">Reconnect Companion</a>' in res["stalePopHtml"]
    assert 'href="fightcadelab://pair">Reconnect Companion</a>' in res["staleHomeHtml"]
    assert res["unpairFetch"]["url"] == "http://127.0.0.1:8765/api/companion/unpair"
    assert res["deleteAccountFetch"]["url"] == "/api/account"
    assert res["tokenAfterDelete"] == ""
    assert res["matchesAfterDelete"] == 0
    assert res["refreshedVideoUrl"] == "https://r2.example/q_mob/r01.mp4?v=1"
    assert res["stackDepthBoth"] == 2
    assert res["byocClosedAfterFirstBack"] is True
    assert res["termsStillOpenAfterFirstBack"] is True
    assert res["termsClosedAfterSecondBack"] is True
