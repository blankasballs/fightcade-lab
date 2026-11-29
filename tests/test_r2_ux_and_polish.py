from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from fightcade_analysis import byoc_r2, match_catalog, share_export

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "src" / "fightcade_analysis" / "web"
LUA_TAKEOVER = REPO_ROOT / "lua" / "replay_takeover.lua"


def _run_node(script: str) -> dict:
    proc = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise AssertionError(f"node exited {proc.returncode}:\nSTDERR:\n{proc.stderr}\nSTDOUT:\n{proc.stdout}")
    return json.loads(proc.stdout.strip())


def test_extract_r2_account_id_formats_and_ssrf_guard() -> None:
    acct = "0123456789abcdef0123456789abcdef"

    # Raw 32-hex account ID
    assert byoc_r2.extract_r2_account_id(acct) == (acct, None)
    assert byoc_r2.extract_r2_account_id(f"  {acct.upper()}  ") == (acct, None)

    # Full S3 endpoint URL (with or without trailing slash / bucket path)
    assert byoc_r2.extract_r2_account_id(f"https://{acct}.r2.cloudflarestorage.com") == (acct, None)
    assert byoc_r2.extract_r2_account_id(f"https://{acct}.r2.cloudflarestorage.com/") == (acct, None)
    assert byoc_r2.extract_r2_account_id(f"https://{acct}.r2.cloudflarestorage.com/my-3s-replays") == (
        acct,
        "my-3s-replays",
    )
    assert byoc_r2.extract_r2_account_id(f"https://{acct}.eu.r2.cloudflarestorage.com/fightcade-replays/") == (
        acct,
        "fightcade-replays",
    )

    # validate_account_id accepts full R2 endpoint URLs and normalizes to lowercase 32-hex
    assert byoc_r2.validate_account_id(f"https://{acct}.r2.cloudflarestorage.com/fightcade-replays") == acct

    # SSRF / non-R2 host rejection
    for bad in (
        "",
        "not-a-hex-id",
        "https://evil.example.com/bucket",
        "http://169.254.169.254/latest/meta-data",
        f"https://{acct}.r2.cloudflarestorage.com.evil.com/bucket",
        f"https://127.0.0.1/{acct}",
    ):
        with pytest.raises(ValueError):
            byoc_r2.extract_r2_account_id(bad)

    # Status exposes setup_dashboard_url cleanly
    st = byoc_r2.get_byoc_status(data_dir=REPO_ROOT / "nonexistent_tmp_dir_for_status")
    assert st["setup_dashboard_url"] == byoc_r2.R2_SETUP_DASHBOARD_URL


def test_processing_queue_enriches_job_match_fields_from_metadata_and_manifest(tmp_path: Path) -> None:
    qid = "1795443936010-2584"
    # Seed cached Fightcade metadata JSON for a third-party match (Kuroda vs Nuki)
    meta_file = tmp_path / "kuroda_matches.json"
    meta_file.write_text(
        json.dumps({
            "summaries": [
                {
                    "quarkid": qid,
                    "p1_name": "Kuroda",
                    "p2_name": "Nuki",
                    "date": 1795443936010,
                }
            ]
        }),
        encoding="utf-8",
    )
    # Seed partial Round-1 mobile manifest with character names
    mf_path = match_catalog.mobile_manifest_path(qid, data_dir=tmp_path)
    mf_path.parent.mkdir(parents=True, exist_ok=True)
    mf_path.write_text(
        json.dumps({
            "version": 3,
            "quark_id": qid,
            "perspective": 1,
            "p1": {"name": "Kuroda", "char_name": "Q", "chars": ["Q"]},
            "p2": {"name": "Nuki", "char_name": "Chun-Li", "chars": ["Chun-Li"]},
            "rounds": [
                {"round_id": 1, "p1_char_name": "Q", "p2_char_name": "Chun-Li"},
            ],
        }),
        encoding="utf-8",
    )

    q = match_catalog.ProcessingQueue(data_dir=tmp_path)
    q._jobs[qid] = {
        "quark_id": qid,
        "perspective": 1,
        "state": "running",
        "phase": "processing",
        "message": "Processing replay...",
        "progress_done": 1,
        "progress_total": 3,
        "updated_at": "2026-11-28T23:00:00",
    }
    jobs = q.list_jobs()
    assert len(jobs) == 1
    j = jobs[0]
    assert j["p1_name"] == "Kuroda"
    assert j["p2_name"] == "Nuki"
    assert j["self_player_name"] == "Kuroda"
    assert j["opp_player_name"] == "Nuki"
    assert j["self_char_name"] == "Q"
    assert j["opp_char_name"] == "Chun-Li"
    assert j["playable_rounds"] == 1


def test_publish_moment_forwards_rotate_share_token_on_settings_save(tmp_path: Path) -> None:
    captured_bodies: list[dict] = []

    def fake_cloud_req(_sess, method, url, *, cloud_token, json_body=None):
        assert method == "PATCH"
        assert url.endswith("/api/moments/cm_existing_1")
        captured_bodies.append(dict(json_body or {}))
        return 200, {
            "ok": True,
            "moment": {
                "id": "cm_existing_1",
                "visibility": "unlisted",
                "share_token": "tok_rotated_999",
                "share_url": "https://fightcadelab.com/m/tok_rotated_999",
                "clip_r2_key": "clips/u1/cm_existing_1/clip.mp4",
            },
        }

    with (
        patch.object(share_export, "_cloud_request_json", side_effect=fake_cloud_req),
        patch.object(share_export, "get_cloud_token", return_value="fcl_test_tok"),
        patch.object(share_export, "get_cloud_base_url", return_value="https://fightcadelab.com"),
    ):
        res = share_export.publish_moment_to_cloud(
            {
                "cloud_moment_id": "cm_existing_1",
                "shared_caption": "Updated caption",
                "include_note_on_share": True,
                "hide_player_names": True,
                "rotate_share_token": True,
            },
            data_dir=tmp_path,
        )

    assert len(captured_bodies) == 1
    assert captured_bodies[0]["rotate_share_token"] is True
    assert captured_bodies[0]["hide_player_names"] is True
    assert res["cloud_share_token"] == "tok_rotated_999"
    assert res["cloud_share_url"] == "https://fightcadelab.com/m/tok_rotated_999"


def test_ui_polish_home_job_labels_matches_notes_and_share_rotate() -> None:
    state_js = (WEB_DIR / "js" / "state.js").as_posix()
    home_js = (WEB_DIR / "js" / "home.js").as_posix()
    matches_js = (WEB_DIR / "js" / "matches.js").as_posix()
    pop_js = (WEB_DIR / "js" / "status_popover.js").as_posix()

    script = f"""
const fs = require("fs");
const vm = require("vm");

let _copiedText = null;
let _copiedMsg = null;
let _toasts = [];
let _lastPost = null;

function makeEl(id) {{
  return {{
    id,
    innerHTML: "",
    textContent: "",
    value: "",
    style: {{}},
    classList: {{
      _s: new Set(),
      add(...c) {{ c.forEach(x => this._s.add(x)); }},
      remove(...c) {{ c.forEach(x => this._s.delete(x)); }},
      toggle(c, f) {{ if (f === undefined) {{ if (this._s.has(c)) this._s.delete(c); else this._s.add(c); }} else if (f) this._s.add(c); else this._s.delete(c); }},
      contains(c) {{ return this._s.has(c); }},
    }},
  }};
}}
const _els = {{}};
const document = {{
  getElementById(id) {{ if (!_els[id]) _els[id] = makeEl(id); return _els[id]; }},
  querySelector() {{ return null; }},
  querySelectorAll() {{ return []; }},
  addEventListener() {{}},
  documentElement: {{ clientWidth: 1280, clientHeight: 800 }},
}};
const sandbox = {{
  console, document,
  window: {{
    location: {{ origin: "http://127.0.0.1:8765", pathname: "/", search: "", hash: "" }},
    history: {{ pushState() {{}}, replaceState() {{}}, back() {{}} }},
    innerWidth: 1280,
    innerHeight: 800,
    addEventListener() {{}},
    scrollTo() {{}},
    matchMedia: () => ({{ matches: false }}),
  }},
  history: {{ pushState() {{}}, replaceState() {{}}, back() {{}} }},
  navigator: {{ userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64)" }},
  HTMLVideoElement: {{ prototype: {{}} }},
  localStorage: {{ getItem() {{ return null; }}, setItem() {{}}, removeItem() {{}} }},
  URLSearchParams, Date, Intl, Math, Set, Map, JSON, Array, Object, String, Number, Boolean, RegExp, Promise,
  encodeURIComponent, decodeURIComponent,
  setInterval: () => 1, clearInterval() {{}}, setTimeout, clearTimeout,
  requestAnimationFrame: (fn) => fn(),
}};
sandbox.window.document = sandbox.document;
vm.createContext(sandbox);
for (const p of [{json.dumps(state_js)}, {json.dumps(home_js)}, {json.dumps(matches_js)}, {json.dumps(pop_js)}]) {{
  vm.runInContext(fs.readFileSync(p, "utf8"), sandbox, {{ filename: p }});
}}
sandbox.toast = (msg) => {{ _toasts.push(String(msg)); }};
sandbox.copyText = (txt, msg) => {{ _copiedText = txt; _copiedMsg = msg; }};
sandbox.api = async (path, opts) => {{
  _lastPost = {{ path, body: JSON.parse((opts && opts.body) || "{{}}") }};
  return {{
    ok: true,
    cloud_moment_id: "cm_1",
    cloud_share_token: "tok_new_42",
    cloud_share_url: "https://fightcadelab.com/m/tok_new_42",
    cloud_visibility: "unlisted",
    shared_caption: "Updated",
    include_note_on_share: true,
    hide_player_names: true,
  }};
}};

(async () => {{
  const out = await vm.runInContext(`(async () => {{
    // 1. Home Hero omits "Overlays ready" when has_overlay_data === true, keeps "Generate overlays in Studio" when false
    state.username = "blankasballs";
    state.capabilities.mode = "local_companion";
    state.homeData = {{
      authenticated: true,
      latest_match: {{
        quark_id: "1795443936010-2584",
        status: "ready",
        self_player_name: "blankasballs",
        opp_player_name: "rival",
        self_char_name: "Akuma",
        opp_char_name: "Ken",
        round_count: 3,
        has_overlay_data: true,
      }},
      recent_matches: [],
      focus_goals: {{ active: [], graduated_count: 0, max_active: 3 }},
      playlists: [],
      pulse: {{ notes_total: 0, matchups_count: 0 }},
    }};
    renderHomeWorkbench();
    const heroReadyHtml = document.getElementById("homeContent").innerHTML;

    state.homeData.latest_match.has_overlay_data = false;
    renderHomeWorkbench();
    const heroNoOvHtml = document.getElementById("homeContent").innerHTML;

    // 2. formatJobMatchLabel for self replay, third-party replay, and popover parity
    state.matches = [{{
      quark_id: "1775498444960-1111",
      self_player_name: "blankasballs",
      opp_player_name: "rival",
      self_char_name: "Akuma",
      opp_char_name: "Ken",
    }}];
    const selfJobLabel = formatJobMatchLabel({{ quark_id: "1775498444960-1111", opp_name: "rival" }});
    const thirdPartyLabel = formatJobMatchLabel({{
      quark_id: "1775498444960-2222",
      p1_name: "Kuroda",
      p2_name: "Nuki",
      self_player_name: "Kuroda",
      opp_player_name: "Nuki",
      self_char_name: "Q",
      opp_char_name: "Chun-Li",
      opp_name: "Nuki",
    }});
    const popoverThirdParty = _formatPopoverJobTitle({{
      quark_id: "1775498444960-2222",
      p1_name: "Kuroda",
      p2_name: "Nuki",
      self_char_name: "Q",
      opp_char_name: "Chun-Li",
    }});

    // 3. Matches list uses .match-set-note class for set_note_preview
    state.matches = [{{
      quark_id: "1775498444960-1111",
      status: "ready",
      self_player_name: "blankasballs",
      opp_player_name: "rival",
      self_char_name: "Akuma",
      opp_char_name: "Ken",
      mobile_round_count: 3,
      set_note_preview: "Stop mashing throw on wakeup",
    }}];
    renderMatchList();
    const matchListHtml = document.getElementById("matchList").innerHTML;

    // 4. Share modal button label + Save & Update Link auto-rotates token & copies new link
    state.capabilities.has_cloud_token = true;
    state.shareModal = {{
      item: {{
        id: "m1",
        quark_id: "1775498444960-1111",
        round_id: 1,
        cloud_moment_id: "cm_1",
        cloud_visibility: "unlisted",
        cloud_share_url: "https://fightcadelab.com/m/tok_old_1",
      }},
      caption: "Updated",
      includeNote: true,
      hideNames: true,
      busy: false,
      busyAction: "",
      downloading: false,
      error: "",
    }};
    renderShareModal();
    const shareModalHtml = document.getElementById("shareBundleBody").innerHTML;
    await publishActiveShareMoment(true);

    return {{
      heroReadyHtml,
      heroNoOvHtml,
      selfJobLabel,
      thirdPartyLabel,
      popoverThirdParty,
      matchListHtml,
      shareModalHtml,
      updatedShareUrl: state.shareModal.item.cloud_share_url,
    }};
  }})()`, sandbox);
  console.log(JSON.stringify({{ ...out, lastPost: _lastPost, copiedText: _copiedText, copiedMsg: _copiedMsg, toasts: _toasts }}));
}})();
"""
    res = _run_node(script)

    assert "Overlays ready" not in res["heroReadyHtml"]
    assert "Generate overlays in Studio" in res["heroNoOvHtml"]

    assert res["selfJobLabel"] == "blankasballs (Akuma) vs rival (Ken)"
    assert res["thirdPartyLabel"] == "Kuroda (Q) vs Nuki (Chun-Li)"
    assert "blankasballs" not in res["thirdPartyLabel"]
    assert res["popoverThirdParty"] == "Kuroda (Q) vs Nuki (Chun-Li)"

    assert 'class="match-set-note"' in res["matchListHtml"]
    assert "Stop mashing throw on wakeup" in res["matchListHtml"]

    assert "Save &amp; Update Link" in res["shareModalHtml"]
    assert res["lastPost"]["path"] == "/api/share/publish"
    assert res["lastPost"]["body"]["rotate_share_token"] is True
    assert res["updatedShareUrl"] == "https://fightcadelab.com/m/tok_new_42"
    assert res["copiedText"] == "https://fightcadelab.com/m/tok_new_42"
    assert res["copiedMsg"] == "Settings saved and new link copied (old link invalidated)"


def test_styles_css_matchup_size_and_set_note_monospace() -> None:
    css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")
    m_match = re.search(r"\.match-title\s*\{[^}]*font-size:\s*15px;", css)
    m_hub = re.search(r"\.hub-card-matchup\s*\{[^}]*font-size:\s*15px;", css)
    m_set_note = re.search(r"\.match-set-note\s*\{([^}]*)\}", css, re.DOTALL)
    assert m_match is not None, ".match-title should use font-size: 15px"
    assert m_hub is not None, ".hub-card-matchup should use font-size: 15px"
    assert m_set_note is not None, ".match-set-note rule missing"
    set_note_body = m_set_note.group(1)
    assert "monospace" in set_note_body
    assert "border-left: 3px solid var(--violet)" in set_note_body


def test_native_takeover_menu_accepts_all_6_attack_buttons() -> None:
    lua_src = LUA_TAKEOVER.read_text(encoding="utf-8")
    # Confirm update_native_menu checks all 6 attack buttons and activates enabled actions on any_attack
    m_fn = re.search(r"local function update_native_menu\(live\)[\s\S]*?^end", lua_src, re.MULTILINE)
    assert m_fn is not None
    fn_body = m_fn.group(0)
    for btn in ("Weak Punch", "Medium Punch", "Strong Punch", "Weak Kick", "Medium Kick", "Strong Kick"):
        assert btn in fn_body, f"Expected {btn!r} to be read in update_native_menu"
    assert "any_attack" in fn_body
    assert 'cur.kind == "action"' in fn_body
    assert "Any Btn: Select" in lua_src
