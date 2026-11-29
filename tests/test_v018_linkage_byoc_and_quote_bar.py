"""Verification suite for v0.1.8: Version Floor, Companion Linkage State Machine, Cloud-Presigned BYOC & Parent Quote Bar."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import threading
from unittest.mock import MagicMock, patch

import pytest
import requests

from fightcade_analysis import byoc_r2, companion_bridge, notes_hub, server, tray_app, version
from fightcade_analysis.round_renderer import mobile_replay_dir

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "src" / "fightcade_analysis" / "web"
STATE_JS = WEB_DIR / "js" / "state.js"
STATUS_POP_JS = WEB_DIR / "js" / "status_popover.js"
HOME_JS = WEB_DIR / "js" / "home.js"
MATCHES_JS = WEB_DIR / "js" / "matches.js"
STUDIO_JS = WEB_DIR / "js" / "studio.js"
NOTES_JS = WEB_DIR / "js" / "notes.js"
PLAYLISTS_JS = WEB_DIR / "js" / "playlists.js"
STYLES_CSS = WEB_DIR / "styles.css"


def test_v018_version_alignment():
    assert version.parse_semver(version.COMPANION_VERSION) >= (0, 1, 8)
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{version.COMPANION_VERSION}"' in pyproject


def test_account_switch_isolation_token_rotation_and_cloud_revoke(tmp_path: Path):
    data_dir = tmp_path / "data"
    sel_dir = data_dir / "selections"
    sel_dir.mkdir(parents=True, exist_ok=True)

    # Seed Account A pairing + local files + BYOC + sync_state
    p1 = companion_bridge.issue_pairing_code(data_dir=data_dir)
    res_a = companion_bridge.complete_pairing(
        p1["code"],
        origin="https://fightcadelab.com",
        cloud_token="fcl_cloud_A",
        cloud_user_id="uid_A",
        data_dir=data_dir,
    )
    tok_a = res_a["token"]
    assert res_a["account_switched"] is False

    # Write Account A local selections, byoc_r2.json, and sync_state.json
    (sel_dir / "annotations.jsonl").write_text('{"id":"ann_A1","note":"Alice note"}\n', encoding="utf-8")
    (sel_dir / "playlists.jsonl").write_text('{"id":"pl_A1","name":"Alice playlist"}\n', encoding="utf-8")
    (data_dir / "byoc_r2.json").write_text('{"bucket_name":"alice-bucket"}', encoding="utf-8")
    (sel_dir / "sync_state.json").write_text('{"cursor":"2026-11-29T00:00:00Z"}', encoding="utf-8")

    # Switch to Account B -> best-effort revokes Alice's cloud_token, rotates local_token,
    # clears byoc_r2.json + sync_state.json, and archives Alice's JSONLs under accounts/uid_A/
    p2 = companion_bridge.issue_pairing_code(data_dir=data_dir)
    revoked_calls: list[str] = []

    def _fake_revoke(tok: str | None, **_kw):
        if tok:
            revoked_calls.append(tok)
        return True

    with patch.object(companion_bridge, "revoke_cloud_token_best_effort", side_effect=_fake_revoke):
        res_b = companion_bridge.complete_pairing(
            p2["code"],
            origin="https://fightcadelab.com",
            cloud_token="fcl_cloud_B",
            cloud_user_id="uid_B",
            data_dir=data_dir,
        )

    assert res_b["account_switched"] is True
    assert res_b["token"] != tok_a  # Local token rotated on account switch!
    assert revoked_calls == ["fcl_cloud_A"]
    assert not (data_dir / "byoc_r2.json").exists()
    assert not (sel_dir / "sync_state.json").exists()
    assert not (sel_dir / "annotations.jsonl").exists()
    assert (sel_dir / "accounts" / "uid_A" / "annotations.jsonl").is_file()

    # Write Account B annotation
    (sel_dir / "annotations.jsonl").write_text('{"id":"ann_B1","note":"Bob note"}\n', encoding="utf-8")

    # Switch BACK to Account A -> restores Alice's JSONLs and archives Bob's JSONLs!
    p3 = companion_bridge.issue_pairing_code(data_dir=data_dir)
    with patch.object(companion_bridge, "revoke_cloud_token_best_effort", side_effect=_fake_revoke):
        res_a2 = companion_bridge.complete_pairing(
            p3["code"],
            origin="https://fightcadelab.com",
            cloud_token="fcl_cloud_A2",
            cloud_user_id="uid_A",
            data_dir=data_dir,
        )
    assert res_a2["account_switched"] is True
    assert "Alice note" in (sel_dir / "annotations.jsonl").read_text(encoding="utf-8")
    assert "Bob note" in (sel_dir / "accounts" / "uid_B" / "annotations.jsonl").read_text(encoding="utf-8")


def test_presigned_byoc_mode_r2_jurisdiction_and_400_xml_diagnostics(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    # Pair with a cloud token, NO local byoc_r2.json
    p = companion_bridge.issue_pairing_code(data_dir=data_dir)
    companion_bridge.complete_pairing(
        p["code"],
        origin="https://fightcadelab.com",
        cloud_token="fcl_cloud_presign",
        cloud_user_id="uid_p",
        data_dir=data_dir,
    )

    # 1. Jurisdiction extraction preserves .eu. and .fedramp.
    acct_hex = "0123456789abcdef0123456789abcdef"
    a_eu, b_eu, j_eu = byoc_r2.extract_r2_account_details(f"https://{acct_hex}.eu.r2.cloudflarestorage.com/my-eu-bucket")
    assert a_eu == acct_hex
    assert b_eu == "my-eu-bucket"
    assert j_eu == "eu"
    assert byoc_r2._r2_host(a_eu, j_eu) == f"{acct_hex}.eu.r2.cloudflarestorage.com"

    # 2. HTTP 400 XML error parsing produces actionable message
    xml_body = b"<Error><Code>InvalidBucketName</Code><Message>Bucket name is invalid</Message></Error>"
    s3_code, s3_msg = byoc_r2._parse_s3_error_xml(xml_body)
    msg = byoc_r2._format_s3_400_message(s3_code, s3_msg)
    assert "InvalidBucketName" in msg
    assert "Bucket name is invalid" in msg

    # 3. Cloud-presigned mode fallback when local byoc_r2.json is absent
    byoc_r2.invalidate_cloud_byoc_cache()
    cloud_status_payload = {
        "connected": True,
        "bucket_name": "second-pc-bucket",
        "account_id_masked": "0123••••cdef",
        "cap_gb": 9.0,
        "used_bytes": 500000,
        "synced_count": 1,
        "synced_quark_ids": ["5771122-8888"],
        "synced_matches": [{"quark_id": "5771122-8888", "byoc_bytes": 500000, "keys": ["replays/5771122-8888/r01.mp4"]}],
    }

    with patch.object(byoc_r2, "_cloud_request", return_value=cloud_status_payload):
        st = byoc_r2.get_byoc_status(data_dir=data_dir)
    assert st["connected"] is True
    assert st["mode"] == "cloud_presigned"
    assert st["bucket_name"] == "second-pc-bucket"
    assert st["synced_quark_ids"] == ["5771122-8888"]

    # 4. sync_match_to_byoc works in cloud_presigned mode using presigned PUT URLs
    qid = "5771122-9999"
    rep_dir = mobile_replay_dir(qid, data_dir=data_dir)
    rep_dir.mkdir(parents=True, exist_ok=True)
    (rep_dir / "r01.mp4").write_bytes(b"FAKE_MP4")
    (rep_dir / "r01_overlay.json").write_text('{"frames":[]}', encoding="utf-8")
    (rep_dir / "manifest.json").write_text(
        json.dumps(
            {
                "quark_id": qid,
                "p1_name": "Alice",
                "p2_name": "Bob",
                "p1_char_name": "Ken",
                "p2_char_name": "Chun-Li",
                "perspective": 1,
                "rounds": [
                    {
                        "round_id": 1,
                        "filename": "r01.mp4",
                        "start_gf": 100,
                        "end_gf": 300,
                        "frame_count": 201,
                        "fps": 60,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    put_urls_seen: list[str] = []

    def _fake_cloud_req(method: str, path: str, *, json_body=None, **_kw):
        if path == "/api/byoc/status":
            return cloud_status_payload
        if path == "/api/byoc/presign-upload":
            keys = list((json_body or {}).get("keys") or [])
            return {
                "ok": True,
                "bucket_name": "second-pc-bucket",
                "urls": {k: f"https://presigned.example/{k}?X-Amz-Signature=ok" for k in keys},
                "expires_in": 900,
            }
        if path == "/api/byoc/matches":
            return {"ok": True, "quark_id": qid}
        raise byoc_r2.ByocError(f"Unexpected path: {path}", status_code=404)

    class _FakeResp:
        status_code = 200
        content = b""

    def _fake_put(url, **_kw):
        put_urls_seen.append(url)
        return _FakeResp()

    byoc_r2.invalidate_cloud_byoc_cache()
    with (
        patch.object(byoc_r2, "_cloud_request", side_effect=_fake_cloud_req),
        patch.object(byoc_r2.requests, "put", side_effect=_fake_put),
    ):
        sync_res = byoc_r2.sync_match_to_byoc(qid, data_dir=data_dir)

    assert sync_res["ok"] is True
    assert any(f"replays/{qid}/r01.mp4" in u for u in put_urls_seen)
    assert any(f"replays/{qid}/r01_overlay.json.gz" in u for u in put_urls_seen)


def test_local_parent_note_attachment_in_notes_hub_and_manifest(tmp_path: Path):
    data_dir = tmp_path / "data"
    sel_dir = data_dir / "selections"
    sel_dir.mkdir(parents=True, exist_ok=True)
    qid = "5771122-4444"
    rep_dir = mobile_replay_dir(qid, data_dir=data_dir)
    rep_dir.mkdir(parents=True, exist_ok=True)
    (rep_dir / "r01.mp4").write_bytes(b"FAKE")
    (rep_dir / "manifest.json").write_text(
        json.dumps(
            {
                "quark_id": qid,
                "perspective": 1,
                "p1_name": "Alice",
                "p2_name": "Bob",
                "rounds": [{"round_id": 1, "filename": "r01.mp4", "start_gf": 100, "end_gf": 400, "frame_count": 301, "fps": 60}],
            }
        ),
        encoding="utf-8",
    )
    (sel_dir / "annotations.jsonl").write_text(
        json.dumps(
            {
                "id": "ann_p1",
                "source": "annotation",
                "quark_id": qid,
                "round_id": 1,
                "perspective": 1,
                "start_gf": 120,
                "end_gf": 240,
                "anchor_gf": 150,
                "kind": "question",
                "note": "How to escape Makoto corner stun setup?",
                "tags": ["defense"],
            }
        )
        + "\n"
        + json.dumps(
            {
                "id": "resp_c1",
                "source": "takeover_response",
                "parent_moment_id": "ann_p1",
                "quark_id": qid,
                "round_id": 1,
                "perspective": 1,
                "start_gf": 130,
                "end_gf": 210,
                "anchor_gf": 150,
                "kind": "response",
                "note": "Backdash on frame 3 after Hayate",
                "tags": ["defense"],
                "frame_count": 90,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    hub = notes_hub.list_collated_notes(data_dir=data_dir)
    resp_entry = next(n for n in hub["notes"] if n["id"] == "resp_c1")
    assert resp_entry["parent_note"] == "How to escape Makoto corner stun setup?"

    # Also verify server /api/replays/:qid/manifest attaches parent_note
    httpd = server.create_server(host="127.0.0.1", port=0, data_dir=data_dir)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        port = httpd.server_address[1]
        r = requests.get(f"http://127.0.0.1:{port}/api/replays/{qid}/manifest", timeout=5)
        assert r.status_code == 200
        anns = r.json()["annotations"]
        resp_ann = next(a for a in anns if a["id"] == "resp_c1")
        assert resp_ann["parent_note"] == "How to escape Makoto corner stun setup?"

        # Cross-origin /api/queue/scan blocked without token (401 companion_token_invalid)
        r_scan_no_tok = requests.post(
            f"http://127.0.0.1:{port}/api/queue/scan",
            json={"username": "Alice"},
            headers={"Origin": "https://fightcadelab.com"},
            timeout=5,
        )
        assert r_scan_no_tok.status_code == 401
        assert r_scan_no_tok.json().get("code") == "companion_token_invalid"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_tray_tooltip_and_unpair_command():
    assert tray_app.CMD_UNPAIR_ACCOUNT == 1008
    assert "Watching" in tray_app.format_tray_tooltip(paired=True, watcher_paused=False)
    assert "Paused" in tray_app.format_tray_tooltip(paired=True, watcher_paused=True)
    assert "Unpaired" in tray_app.format_tray_tooltip(paired=False, watcher_paused=False)
    for paired in (True, False):
        for paused in (True, False):
            tip = tray_app.format_tray_tooltip(paired=paired, watcher_paused=paused)
            assert "—" not in tip


def test_frontend_linkage_state_machine_and_parent_quote_bar_in_node():
    css = STYLES_CSS.read_text(encoding="utf-8")
    assert ".dot.offline" in css
    assert ".status-pill.offline" in css
    assert ".parent-quote-bar" in css
    assert ".home-link-banner" in css

    script = f"""
const fs = require("fs");
const vm = require("vm");

const elements = Object.create(null);
function makeEl(id) {{
  if (!elements[id]) {{
    const clsSet = new Set();
    elements[id] = {{
      id,
      innerHTML: "",
      textContent: "",
      value: "",
      checked: false,
      disabled: false,
      style: {{}},
      dataset: {{}},
      _attrs: {{}},
      classList: {{
        add(...cs) {{ cs.forEach(c => clsSet.add(c)); }},
        remove(...cs) {{ cs.forEach(c => clsSet.delete(c)); }},
        toggle(c, f) {{ if (f === undefined) {{ if (clsSet.has(c)) clsSet.delete(c); else clsSet.add(c); }} else if (f) clsSet.add(c); else clsSet.delete(c); }},
        contains(c) {{ return clsSet.has(c); }},
        _arr: () => Array.from(clsSet),
      }},
      setAttribute(k, v) {{ this._attrs[k] = String(v); }},
      getAttribute(k) {{ return this._attrs[k]; }},
      removeAttribute(k) {{ delete this._attrs[k]; }},
      getBoundingClientRect: () => ({{ bottom: 48, right: 900, height: 32 }}),
      querySelector: () => null,
      querySelectorAll: () => [],
      addEventListener() {{}},
      appendChild() {{}},
      focus() {{}},
      setSelectionRange() {{}},
      getContext: () => ({{ clearRect() {{}}, save() {{}}, restore() {{}}, fillRect() {{}}, strokeRect() {{}} }}),
    }};
  }}
  return elements[id];
}}

let mockMobile = false;
const store = Object.create(null);
const sandbox = {{
  console,
  window: {{
    innerWidth: 1280,
    __FC_BOOTSTRAP__: {{ mode: "hosted_web", initialRoute: "", minCompanionVersion: "0.1.2", latestCompanionVersion: "0.1.2" }},
    location: {{ pathname: "/", search: "", hash: "", origin: "https://fightcadelab.com" }},
    history: {{ pushState() {{}}, replaceState() {{}}, back() {{}} }},
    addEventListener() {{}},
    matchMedia: () => ({{ matches: false }}),
  }},
  document: {{
    title: "",
    hidden: false,
    documentElement: {{ clientWidth: 1280, clientHeight: 800, getAttribute: () => "dark", setAttribute() {{}}, classList: {{ toggle() {{}} }} }},
    body: {{ classList: {{ toggle() {{}} }} }},
    getElementById: (id) => makeEl(id),
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener() {{}},
    createElement: (tag) => makeEl("el_" + tag + "_" + Math.random()),
  }},
  HTMLVideoElement: {{ prototype: {{}} }},
  navigator: {{ userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64)" }},
  localStorage: {{
    getItem: (k) => (k in store ? store[k] : null),
    setItem: (k, v) => {{ store[k] = String(v); }},
    removeItem: (k) => {{ delete store[k]; }},
  }},
  Date, Intl, Set, Map, Math, Number, String, Array, Object, Boolean, JSON, Promise, URLSearchParams, encodeURIComponent, decodeURIComponent,
  setInterval: () => 1, clearInterval() {{}}, setTimeout: () => 0, clearTimeout() {{}},
  requestAnimationFrame: (fn) => fn(),
  renderTagPickerHtml: () => "",
  renderCollectionPickerHtml: () => "",
  renderSystemOriginBadgeHtml: () => "",
  formatMatchLabelHtml: () => "Alice vs Bob",
  formatMatchLabelText: () => "Alice vs Bob",
  formatRelativeTime: () => "2m ago",
  formatTimestampWithTz: () => "today",
  formatDuration: () => "2m",
  formatClipDuration: () => "2.0s",
  getDisplayTagsForItem: (it) => it.tags || [],
  isProCorpusEnabled: () => false,
  canTakeoverNow: () => false,
  _getMockMobile: () => mockMobile,
  _setMockMobile: (v) => {{ mockMobile = Boolean(v); }},
  _elements: elements,
}};
sandbox.window.document = sandbox.document;
vm.createContext(sandbox);

for (const p of [{json.dumps(str(STATE_JS))}, {json.dumps(str(STATUS_POP_JS))}, {json.dumps(str(HOME_JS))}, {json.dumps(str(MATCHES_JS))}, {json.dumps(str(STUDIO_JS))}, {json.dumps(str(NOTES_JS))}, {json.dumps(str(PLAYLISTS_JS))}]) {{
  vm.runInContext(fs.readFileSync(p, "utf8"), sandbox);
}}
""" + r"""
// Run assertions inside the VM context so lexical const `state` is directly accessible
vm.runInContext(`
isMobileDevice = () => _getMockMobile();

// 1. Verify getCompanionLinkState() across states + pill dot classes
const linkResults = {};
state.auth = { authenticated: false, user: null, has_companion: false, has_byoc: false };
linkResults.signedOut = getCompanionLinkState();

state.auth = { authenticated: true, user: { user_id: "u1", discord_username: "Alice" }, has_companion: true, has_byoc: true };
_setMockMobile(true);
linkResults.mobile = getCompanionLinkState();
updateStatusPillUi();
const mobilePill = _elements["statusPillText"].textContent;
const mobilePopHtml = buildStatusPopoverHtml();
_setMockMobile(false);

state.companionBridge = { reachable: true, connected: false };
linkResults.reachable = getCompanionLinkState();
renderHostedByocFunnel(true);
const matchesReachableHtml = _elements["matchList"].innerHTML;

// Desktop BYOC home banner when reachable & latest_match exists
state.homeData = {
  latest_match: { quark_id: "q1", status: "ready", self_char_name: "Ken", opp_char_name: "Chun-Li" },
  recent_matches: [],
  focus_goals: { active: [], graduated_count: 0, max_active: 3 },
  playlists: [],
  pulse: { notes_total: 0, matchups_count: 0 },
};
renderHomeWorkbench();
const homeBannerHtml = _elements["homeContent"].innerHTML;

// Bound healthy vs bound paused vs bound_cloud_unlinked
state.companionConnected = true;
setCompanionToken("fcl_live_tok");
state.capabilities = { mode: "hosted_web", has_cloud_token: true, environment: { fbneo_found: true, rom_found: true, ffmpeg_found: true } };
state.watcher = { running: true, enabled: true, paused: false, phase: "idle" };
linkResults.boundHealthy = getCompanionLinkState();
updateStatusPillUi();
const healthyClasses = _elements["btnStatusPill"].classList._arr();

state.watcher = { running: true, enabled: true, paused: true, phase: "paused" };
linkResults.boundPaused = getCompanionLinkState();
updateStatusPillUi();
const pausedPill = _elements["statusPillText"].textContent;
const pausedPopHtml = buildStatusPopoverHtml();

state.watcher = { running: true, enabled: true, paused: false, phase: "idle" };
state.capabilities.has_cloud_token = false;
linkResults.boundCloudUnlinked = getCompanionLinkState();
updateStatusPillUi();
const unlinkedPill = _elements["statusPillText"].textContent;

// 2. Verify companionApi() keeps local pairing intact on 401 cloud_not_connected
state.capabilities.has_cloud_token = true;
fetch = async () => ({
  ok: false,
  status: 401,
  text: async () => JSON.stringify({ ok: false, code: "cloud_not_connected", error: "Connect cloud account" }),
  json: async () => ({ ok: false, code: "cloud_not_connected", error: "Connect cloud account" }),
});
let errCode = "";
companionApi("/api/share/publish", { method: "POST", body: "{}" }).catch(e => { errCode = e.code || ""; }).then(() => {
  const stillBoundAfterCloud401 = isCompanionBound();
  const hasCloudAfter401 = state.capabilities.has_cloud_token;

  // 3. Verify Labbed Answer Parent Quote Bar across Studio, Notes Hub, and Moment Viewer
  const parentNote = "How do I beat Chun cr.MK xx SA2 here?";
  const respObj = {
    id: "resp_1",
    item_id: "resp_1",
    source: "takeover_response",
    is_response_clip: true,
    parent_moment_id: "ann_1",
    parent_note: parentNote,
    quark_id: "q1",
    round_id: 1,
    perspective: 1,
    start_gf: 100,
    end_gf: 220,
    anchor_gf: 120,
    kind: "response",
    note: "Parry the 2nd hit and sweep",
    tags: ["parry"],
    has_video: true,
    editable: true,
    video_url: "/clips/resp_1.mp4",
    response_clip_url: "/clips/resp_1.mp4",
  };

  // Notes Hub: nested view (OMIT quote bar) vs standalone view (SHOW quote bar) vs edit mode (SHOW quote bar above textarea, clean textarea!)
  state.hubEditId = null;
  const notesNestedView = renderHubNoteCardHtml(respObj, [], true);
  const notesStandaloneView = renderHubNoteCardHtml(respObj, [], false);
  state.hubEditId = "resp_1";
  const notesEditHtml = renderHubNoteCardHtml(respObj, [], true);
  state.hubEditId = null;

  // Studio: nested view (OMIT) vs orphan view (SHOW) vs edit mode (SHOW above textarea)
  state.activeManifest = { quark_id: "q1", perspective: 1, rounds: [{ round_id: 1, start_gf: 0, end_gf: 600, fps: 60 }] };
  state.studioEditId = null;
  const studioNestedView = _renderStudioResponseCardHtml(respObj, state.activeManifest, state.activeManifest.rounds[0], true);
  const studioOrphanView = _renderStudioResponseCardHtml(respObj, state.activeManifest, state.activeManifest.rounds[0], false);
  state.studioEditId = "resp_1";
  state.studioEditText = "Parry the 2nd hit and sweep";
  const studioEditHtml = _renderStudioResponseCardHtml(respObj, state.activeManifest, state.activeManifest.rounds[0], true);
  state.studioEditId = null;

  // Moment Viewer (Watch Mode): always standalone (SHOW in both view & edit)
  state.watchAdhocItems = [respObj];
  state.watchPlaylistId = "__adhoc__";
  state.watchIndex = 0;
  state.watchEditingNote = false;
  renderWatchSidePanel();
  const watchViewHtml = _elements["watchSidePanel"].innerHTML;
  state.watchEditingNote = true;
  state.watchEditDraft = "Parry the 2nd hit and sweep";
  renderWatchSidePanel();
  const watchEditHtml = _elements["watchSidePanel"].innerHTML;

  // 4. Share Moment button hidden when unbound & unshared, shown when already shared
  state.companionConnected = false;
  setCompanionToken("");
  const unboundUnsharedCard = renderHubNoteCardHtml(respObj, [], false);
  const unboundSharedCard = renderHubNoteCardHtml({ ...respObj, cloud_visibility: "unlisted", cloud_share_url: "https://fightcadelab.com/m/s_123" }, [], false);

  console.log(JSON.stringify({
    linkResults,
    mobilePill,
    mobilePopHtml,
    matchesReachableHtml,
    homeBannerHtml,
    healthyClasses,
    pausedPill,
    pausedPopHtml,
    unlinkedPill,
    errCode,
    stillBoundAfterCloud401,
    hasCloudAfter401,
    notesNestedView,
    notesStandaloneView,
    notesEditHtml,
    studioNestedView,
    studioOrphanView,
    studioEditHtml,
    watchViewHtml,
    watchEditHtml,
    unboundUnsharedCard,
    unboundSharedCard,
  }));
});
`, sandbox);
"""
    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, f"Node error: {proc.stderr}\nStdout: {proc.stdout}"
    res = json.loads(proc.stdout.strip())

    # Linkage state machine
    assert res["linkResults"]["signedOut"] == "signed_out"
    assert res["linkResults"]["mobile"] == "mobile_cloud"
    assert res["linkResults"]["reachable"] == "reachable_unbound"
    assert res["linkResults"]["boundHealthy"] == "bound_healthy"
    assert res["linkResults"]["boundPaused"] == "bound_paused"
    assert res["linkResults"]["boundCloudUnlinked"] == "bound_cloud_unlinked"

    # Mobile pill & popover: zero Companion Offline / Download Companion
    assert res["mobilePill"] == "Mobile"
    assert "Companion Offline" not in res["mobilePopHtml"]
    assert "Download Companion" not in res["mobilePopHtml"]
    assert "Mobile Mode" in res["mobilePopHtml"]

    # Matches funnel when reachable: never DESKTOP COMPANION OFFLINE
    assert "DESKTOP COMPANION OFFLINE" not in res["matchesReachableHtml"]
    assert "DESKTOP COMPANION READY" in res["matchesReachableHtml"]

    # Home banner when BYOC latest_match + reachable Companion
    assert "home-link-banner" in res["homeBannerHtml"]
    assert 'href="fightcadelab://pair"' in res["homeBannerHtml"]

    # Emerald green reserved for bound_healthy
    assert "busy" not in res["healthyClasses"]
    assert "err" not in res["healthyClasses"]
    assert "offline" not in res["healthyClasses"]

    # Watcher paused + cloud unlinked
    assert res["pausedPill"] == "Paused"
    assert "Resume" in res["pausedPopHtml"]
    assert res["unlinkedPill"] == "Reconnect Cloud"

    # 401 cloud_not_connected keeps local binding intact!
    assert res["errCode"] == "cloud_not_connected"
    assert res["stillBoundAfterCloud401"] is True
    assert res["hasCloudAfter401"] is False

    # Parent Quote Bar rules (edit = always shown above textarea, textarea clean; view = standalone ONLY)
    q = "How do I beat Chun cr.MK xx SA2 here?"
    assert "parent-quote-bar" not in res["notesNestedView"]
    assert "parent-quote-bar" in res["notesStandaloneView"]
    assert q in res["notesStandaloneView"]
    assert "parent-quote-bar" in res["notesEditHtml"]
    assert res["notesEditHtml"].index("parent-quote-bar") < res["notesEditHtml"].index("<textarea")
    assert f">{q}</textarea>" not in res["notesEditHtml"]

    assert "parent-quote-bar" not in res["studioNestedView"]
    assert "parent-quote-bar" in res["studioOrphanView"]
    assert "parent-quote-bar" in res["studioEditHtml"]
    assert res["studioEditHtml"].index("parent-quote-bar") < res["studioEditHtml"].index("<textarea")

    assert "parent-quote-bar" in res["watchViewHtml"]
    assert "parent-quote-bar" in res["watchEditHtml"]
    assert res["watchEditHtml"].index("parent-quote-bar") < res["watchEditHtml"].index("<textarea")

    # Share Moment gating in unbound hosted mode
    assert "↗ Share Moment" not in res["unboundUnsharedCard"]
    assert "↗ Share Moment" in res["unboundSharedCard"]

    # Zero em dashes across all rendered outputs
    for k in ("mobilePopHtml", "matchesReachableHtml", "homeBannerHtml", "pausedPopHtml", "notesEditHtml", "watchViewHtml"):
        assert "—" not in res[k], f"Em dash found in {k}"
