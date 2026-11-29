"""Tests for hosted_web mode Home Hero, Matches zero-404 guard, and Notes empty states."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = ROOT / "src" / "fightcade_analysis" / "web"
INDEX_HTML = WEB_DIR / "index.html"
STATE_JS = WEB_DIR / "js" / "state.js"
HOME_JS = WEB_DIR / "js" / "home.js"
MATCHES_JS = WEB_DIR / "js" / "matches.js"
NOTES_JS = WEB_DIR / "js" / "notes.js"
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


def _build_vm_script(mode: str, body_js: str) -> str:
    return f"""
const fs = require("fs");
const vm = require("vm");

const loc = {{ pathname: "/", search: "", hash: "", origin: "https://fightcadelab.com" }};
const elements = Object.create(null);
function makeEl(id) {{
  if (!elements[id]) {{
    const initHidden = ["navInsights", "viewAbout", "viewMatches", "viewNotes", "viewInsights", "viewStudio", "viewReport", "viewShared", "studioBreadcrumb", "crumbMatchup"].includes(id);
    elements[id] = {{
      id,
      innerHTML: "",
      textContent: "",
      value: "",
      disabled: false,
      style: {{}},
      dataset: {{}},
      _attrs: {{}},
      classList: {{
        _set: new Set(initHidden ? ["hidden"] : []),
        add(...cs) {{ cs.forEach(c => this._set.add(c)); }},
        remove(...cs) {{ cs.forEach(c => this._set.delete(c)); }},
        toggle(c, force) {{
          if (force === undefined) {{
            if (this._set.has(c)) this._set.delete(c); else this._set.add(c);
          }} else if (force) {{
            this._set.add(c);
          }} else {{
            this._set.delete(c);
          }}
        }},
        contains(c) {{ return this._set.has(c); }},
      }},
      setAttribute(k, v) {{ this._attrs[k] = String(v); }},
      getAttribute(k) {{ return this._attrs[k]; }},
      removeAttribute(k) {{ delete this._attrs[k]; }},
      addEventListener() {{}},
      querySelector: () => null,
      querySelectorAll: () => [],
    }};
  }}
  return elements[id];
}}

const apiCalls = [];
const toastCalls = [];

const sandbox = {{
  console,
  window: {{
    innerWidth: 1200,
    __FC_BOOTSTRAP__: {{ mode: {json.dumps(mode)}, initialRoute: "" }},
    location: loc,
    history: {{ pushState() {{}}, replaceState() {{}}, back() {{}} }},
    addEventListener() {{}},
    scrollTo: () => {{}},
    matchMedia: () => ({{ matches: false }}),
  }},
  history: {{ pushState() {{}}, replaceState() {{}}, back() {{}} }},
  document: {{
    title: "",
    hidden: false,
    documentElement: {{ getAttribute: () => "dark", setAttribute: () => {{}}, classList: {{ toggle() {{}} }} }},
    body: {{ classList: {{ toggle() {{}} }} }},
    getElementById: (id) => makeEl(id),
    querySelector: (sel) => sel === "#viewMatches > .card" ? makeEl("matchesFilterCard") : null,
    querySelectorAll: () => [],
    addEventListener: () => {{}},
  }},
  HTMLVideoElement: {{ prototype: {{}} }},
  localStorage: (() => {{ const _m = Object.create(null); return {{ getItem: (k) => (k in _m ? _m[k] : null), setItem: (k, v) => {{ _m[k] = String(v); }}, removeItem: (k) => {{ delete _m[k]; }} }}; }})(),
  Date, Intl, Set, Map, Math, Number, String, Array, Object, Boolean, JSON, Promise, URLSearchParams, encodeURIComponent, decodeURIComponent,
  setInterval: () => 1, clearInterval: () => {{}}, setTimeout: () => 0, clearTimeout: () => {{}},
  syncThemeUi: () => {{}},
  initMobileTopbarAutoHide: () => {{}},
  initDesktopTooltips: () => {{}},
  setTopbarHidden: () => {{}},
  updateStatusPillUi: () => {{}},
  checkForNewTakeoverResponses: () => {{}},
  _elements: elements,
  _apiCalls: apiCalls,
  _toastCalls: toastCalls,
}};
sandbox.window.document = sandbox.document;
vm.createContext(sandbox);

vm.runInContext(fs.readFileSync({json.dumps(str(STATE_JS))}, "utf8"), sandbox);
vm.runInContext(fs.readFileSync({json.dumps(str(HOME_JS))}, "utf8"), sandbox);
vm.runInContext(fs.readFileSync({json.dumps(str(MATCHES_JS))}, "utf8"), sandbox);
vm.runInContext(fs.readFileSync({json.dumps(str(NOTES_JS))}, "utf8"), sandbox);
const appSrc = fs.readFileSync({json.dumps(str(APP_JS))}, "utf8").replace(/initApp\\(\\);\\s*$/, "");
vm.runInContext(appSrc, sandbox);

vm.runInContext(`
  toast = (msg) => {{ _toastCalls.push(String(msg)); }};
  api = async (url) => {{
    _apiCalls.push(String(url));
    if (String(url).startsWith("/api/matches")) {{
      return {{ ok: true, matches: [], counts: {{ total: 0, ready: 0, unprocessed: 0, with_notes: 0 }}, available_chars: {{ self: [], opp: [] }}, last_refreshed: null }};
    }}
    return {{ ok: true }};
  }};
`, sandbox);

(async () => {{
  const out = await vm.runInContext(`(async () => {{
{body_js}
  }})()`, sandbox);
  console.log(JSON.stringify(out));
}})();
"""


def test_hosted_home_hero_signed_out_and_signed_in_vs_local_wizard():
    hosted_script = _build_vm_script(
        "hosted_web",
        """
    state.homeData = {
      latest_match: null,
      recent_matches: [],
      focus_goals: { active: [], graduated_count: 0, max_active: 3 },
      playlists: [],
      playlists_total: 0,
      pulse: { notes_total: 0, matchups_count: 0, untriaged_marks: 0, latest_insight: null },
    };

    // 1. Signed-out hosted web
    state.auth = { authenticated: false, user: null, quota: null };
    state.companionConnected = false;
    renderHomeWorkbench();
    const signedOutHtml = _elements["homeContent"].innerHTML;

    // 2. Signed-in hosted web (Companion offline, 2 shared clips)
    state.auth = { authenticated: true, user: { user_id: "usr_akuma", discord_username: "AkumaMain" }, quota: null };
    state.homeData.pulse = { notes_total: 2, matchups_count: 2, untriaged_marks: 0, latest_insight: null };
    state.companionConnected = false;
    state.companionBridge = { connected: false, reachable: false, install_id: null, cloud_user_id: null };
    state.companionAccountMismatch = false;
    renderHomeWorkbench();
    const signedInNoCompHtml = _elements["homeContent"].innerHTML;

    // 2b. Signed-in hosted web (Companion reachable, unpaired -> Connect Companion CTA + permission note, no offline hint)
    state.companionBridge = { connected: false, reachable: true, install_id: "fc_1", cloud_user_id: null };
    renderHomeWorkbench();
    const signedInReachableHtml = _elements["homeContent"].innerHTML;

    // 2c. Signed-in hosted web (Account mismatch -> Reconnect Companion for AkumaMain)
    state.companionAccountMismatch = true;
    renderHomeWorkbench();
    const signedInMismatchHtml = _elements["homeContent"].innerHTML;

    // 3. Signed-in hosted web (Companion bound with token, 0 local matches -> desktop First-Run username input!)
    state.companionAccountMismatch = false;
    state.companionConnected = true;
    localStorage.setItem("fc_companion_token", "fcl_bound_tok");
    state.homeData.pulse = { notes_total: 0, matchups_count: 0, untriaged_marks: 0, latest_insight: null };
    renderHomeWorkbench();
    const signedInCompHtml = _elements["homeContent"].innerHTML;

    return { signedOutHtml, signedInNoCompHtml, signedInReachableHtml, signedInMismatchHtml, signedInCompHtml };
        """,
    )
    res = _run_node(hosted_script)

    so = res["signedOutHtml"]
    assert "homeFirstUser" not in so
    assert "homeFirstRunProcessLatest" not in so
    assert "Refresh Only" not in so
    assert "—" not in so and "&mdash;" not in so.lower()
    assert "FIGHTCADE LAB" in so
    assert "3rd Strike replay review, matchup notes, and Replay Takeover." in so
    assert "/assets/img/icon-512.png" in so
    assert "/assets/img/header-astro-lab.jpg" not in so
    assert 'href="/api/auth/discord/start?next=%2F"' in so
    assert "Sign in with Discord" in so
    assert "Download Windows Companion →" in so
    assert "https://github.com/blankasballs/fightcade-lab/releases" in so
    # Empty workbench cards hidden when signed out
    assert "workbench-grid" not in so
    assert "Active Focuses" not in so
    assert "Matchup Notebook" not in so

    si_no = res["signedInNoCompHtml"]
    assert "homeFirstUser" not in si_no
    assert "homeFirstRunProcessLatest" not in si_no
    assert "FIGHTCADE LAB · CLOUD" in si_no
    assert "Welcome back, AkumaMain" in si_no
    assert "Download Windows Companion →" in si_no
    assert "Brave users: allow Shields for this site" in si_no
    assert "Open My Shared Clips →" in si_no
    assert "Active Focuses" in si_no
    assert "Playlists" in si_no
    assert "Matchup Notebook" in si_no
    assert "2 saved moments across 2 matchups" in si_no
    si_hero_only = si_no.split("workbench-grid")[0]
    assert "—" not in si_hero_only and "&mdash;" not in si_hero_only.lower()

    si_reach = res["signedInReachableHtml"]
    assert 'href="fightcadelab://pair"' in si_reach
    assert "Connect Companion" in si_reach
    assert "Click Allow." in si_reach
    assert "Brave users" not in si_reach

    si_mis = res["signedInMismatchHtml"]
    assert "Reconnect Companion for AkumaMain" in si_mis
    assert 'href="fightcadelab://pair"' in si_mis

    si_comp = res["signedInCompHtml"]
    assert "Download Windows Companion →" not in si_comp
    assert "Open My Shared Clips →" not in si_comp
    assert 'id="homeFirstUser"' in si_comp
    assert "Active Focuses" in si_comp

    # Local Companion First-Run Wizard must remain intact!
    local_script = _build_vm_script(
        "local_companion",
        """
    state.homeData = {
      latest_match: null,
      recent_matches: [],
      focus_goals: { active: [], graduated_count: 0, max_active: 3 },
      playlists: [],
      playlists_total: 0,
      pulse: { notes_total: 0, matchups_count: 0, untriaged_marks: 0, latest_insight: null },
    };
    renderHomeWorkbench();
    return { localHtml: _elements["homeContent"].innerHTML };
        """,
    )
    local_res = _run_node(local_script)
    assert 'id="homeFirstUser"' in local_res["localHtml"]
    assert "homeFirstRunProcessLatest()" in local_res["localHtml"]
    assert "Refresh Only" in local_res["localHtml"]
    assert "/assets/img/icon-512.png" in si_no
    assert "/assets/img/icon-512.png" in local_res["localHtml"]
    assert "/assets/img/header-astro-lab.jpg" not in si_no
    assert "/assets/img/header-astro-lab.jpg" not in local_res["localHtml"]

    # Light-mode hero art backdrop uses cool-slate gradient instead of #0b0f19, while header-astro-lab.jpg stays intact for OG/README
    css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")
    light_idx = css.index('html[data-theme="light"] .hero-welcome-art {')
    light_block = css[light_idx : css.index("}", light_idx) + 1]
    assert "#eef2f7" in light_block and "#e2e8f0" in light_block
    assert "#0b0f19" not in light_block
    img_idx = css.index(".hero-welcome-art img {")
    img_block = css[img_idx : css.index("}", img_idx) + 1]
    assert "object-fit: contain;" in img_block
    assert (WEB_DIR / "img" / "header-astro-lab.jpg").is_file()
    assert "header-astro-lab.jpg" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_hosted_keeps_nav_matches_visible_and_renders_guided_funnel():
    assert 'id="matchesFilterCard"' in INDEX_HTML.read_text(encoding="utf-8")

    hosted_script = _build_vm_script(
        "hosted_web",
        """
    state.activeView = "home";
    state.auth = { authenticated: false, user: null, quota: null, has_byoc: false };
    syncTopNav();
    const navMatchesHiddenOnHome = _elements["navMatches"].classList.contains("hidden");

    // Signed-out /#matches visit in hosted mode renders the guided funnel without calling /api/matches
    await loadMatches();
    await refreshFromFightcade(false);

    return {
      navMatchesHiddenOnHome,
      filterCardHidden: _elements["matchesFilterCard"].classList.contains("hidden"),
      matchListHtml: _elements["matchList"].innerHTML,
      apiCalls: _apiCalls,
      toastCalls: _toastCalls,
    };
        """,
    )
    res = _run_node(hosted_script)
    assert res["navMatchesHiddenOnHome"] is False
    assert res["filterCardHidden"] is True
    assert res["apiCalls"] == []
    assert res["toastCalls"] == []
    assert "Review full matches locally on your PC" in res["matchListHtml"]
    assert "How it stays free →" in res["matchListHtml"]
    assert "Download Windows Companion →" in res["matchListHtml"]
    assert "https://github.com/blankasballs/fightcade-lab/releases" in res["matchListHtml"]

    local_script = _build_vm_script(
        "local_companion",
        """
    state.activeView = "matches";
    syncTopNav();
    const navMatchesHiddenLocal = _elements["navMatches"].classList.contains("hidden");
    await loadMatches();
    return {
      navMatchesHiddenLocal,
      filterCardHiddenLocal: _elements["matchesFilterCard"].classList.contains("hidden"),
      apiCalls: _apiCalls,
    };
        """,
    )
    local_res = _run_node(local_script)
    assert local_res["navMatchesHiddenLocal"] is False
    assert local_res["filterCardHiddenLocal"] is False
    assert any(u.startswith("/api/matches?") for u in local_res["apiCalls"])


def test_hosted_notes_empty_states_signed_out_and_signed_in():
    hosted_script = _build_vm_script(
        "hosted_web",
        """
    // 1. Hosted signed-out empty state
    state.auth = { authenticated: false, user: null, quota: null };
    state.hubNotes = [];
    renderHubNotes();
    const signedOutNotesHtml = _elements["notesHubList"].innerHTML;

    // 2. Hosted signed-in with 0 cloud moments
    state.auth = { authenticated: true, user: { discord_username: "KenMain" }, quota: null };
    state.hubNotes = [];
    renderHubNotes();
    const signedInEmptyHtml = _elements["notesHubList"].innerHTML;

    // 3. Hosted signed-in with moments, filtered to 0 results
    state.hubNotes = [{ id: "m1", entry_type: "moment", kind: "note", note: "Anti-air cr.HP", self_char_name: "Akuma", opp_char_name: "Ken", tags: ["Anti-Air"] }];
    state.notesSearch = "nonexistent-filter-xyz";
    renderHubNotes();
    const signedInFilteredEmptyHtml = _elements["notesHubList"].innerHTML;

    return { signedOutNotesHtml, signedInEmptyHtml, signedInFilteredEmptyHtml };
        """,
    )
    res = _run_node(hosted_script)
    assert "Sign in with Discord to view your shared moments and playlists from any device." in res["signedOutNotesHtml"]
    assert 'href="/api/auth/discord/start?next=%2F%23notes"' in res["signedOutNotesHtml"]
    assert "Pin moments inside Replay Studio" not in res["signedOutNotesHtml"]

    assert "No shared moments in the cloud yet. Use Share Moment in the Windows Companion to publish clips here for mobile review and Discord sharing." in res["signedInEmptyHtml"]
    assert "Pin moments inside Replay Studio" not in res["signedInEmptyHtml"]

    assert "No shared moments match these filters." in res["signedInFilteredEmptyHtml"]

    # Local mode empty state stays intact
    local_script = _build_vm_script(
        "local_companion",
        """
    state.hubNotes = [];
    renderHubNotes();
    return { localNotesHtml: _elements["notesHubList"].innerHTML };
        """,
    )
    local_res = _run_node(local_script)
    assert "Pin moments inside Replay Studio!" in local_res["localNotesHtml"]


def test_unified_bridge_pair_code_strip_logout_isolation_and_blob_revocation():
    script = f"""
const fs = require("fs");
const vm = require("vm");

const store = Object.create(null);
const replacedUrls = [];
const revokedBlobs = [];
const fetchLog = [];
let blobSeq = 0;

const sandbox = {{
  console,
  window: {{
    __FC_BOOTSTRAP__: {{ mode: "hosted_web", companionBase: "http://127.0.0.1:8765" }},
    location: {{ origin: "https://fightcadelab.com", pathname: "/pair", search: "?code=secretcode99", hash: "" }},
    history: {{ replaceState(_s, _t, url) {{ replacedUrls.push(String(url)); }} }},
    addEventListener() {{}},
  }},
  document: {{
    documentElement: {{ getAttribute: () => "dark" }},
    getElementById: () => null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {{}},
  }},
  localStorage: {{
    getItem: (k) => (k in store ? store[k] : null),
    setItem: (k, v) => {{ store[k] = String(v); }},
    removeItem: (k) => {{ delete store[k]; }},
  }},
  URL: {{
    createObjectURL: () => `blob:https://fightcadelab.com/obj-${{++blobSeq}}`,
    revokeObjectURL: (u) => {{ revokedBlobs.push(String(u)); }},
  }},
  fetch: async (url, opts) => {{
    fetchLog.push({{ url: String(url), headers: (opts && opts.headers) || {{}}, method: (opts && opts.method) || "GET" }});
    if (String(url).includes("/replays/")) {{
      return {{ ok: true, status: 200, blob: async () => ({{ size: 128 }}) }};
    }}
    if (String(url).includes("/api/auth/companion-token")) {{
      return {{ ok: true, status: 200, json: async () => ({{ ok: true, token: "cloud_tok_1" }}) }};
    }}
    if (String(url).includes("/api/companion/pair")) {{
      return {{ ok: true, status: 200, json: async () => ({{ ok: true, token: "fcl_local_tok_1", install_id: "fc_1", cloud_user_id: "usr_a" }}) }};
    }}
    if (String(url).includes("/api/companion/ping")) {{
      return {{ ok: true, status: 200, json: async () => ({{ ok: true, token_valid: true, install_id: "fc_1", cloud_user_id: "usr_a" }}) }};
    }}
    if (String(url).includes("/api/capabilities")) {{
      return {{ ok: true, status: 200, json: async () => ({{ ok: true, mode: "local_companion", can_takeover: true, can_render: true }}) }};
    }}
    return {{ ok: true, status: 200, json: async () => ({{ ok: true }}) }};
  }},
  Date, Intl, Set, Map, Math, Number, String, Array, Object, Boolean, JSON, Promise, URLSearchParams, encodeURIComponent, decodeURIComponent,
  setTimeout: () => 0, clearTimeout: () => {{}},
  navigateTo: () => {{}},
  toast: () => {{}},
  updateStatusPillUi: () => {{}},
  renderStatusPopover: () => {{}},
  _replacedUrls: replacedUrls,
  _revokedBlobs: revokedBlobs,
  _fetchLog: fetchLog,
}};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync({json.dumps(str(STATE_JS))}, "utf8"), sandbox);

(async () => {{
  const out = await vm.runInContext(`(async () => {{
    state.auth = {{ authenticated: true, user: {{ user_id: "usr_a", discord_username: "Alice" }} }};
    await handleBrowserPairRoute("secretcode99");
    const boundAfterPair = isCompanionBound();
    const firstReplace = _replacedUrls[0];

    // Fetch two round videos into same slot -> second revokes first!
    const b1 = await resolveMediaSrc("/replays/q1/r01.mp4", "studio_round");
    const b2 = await resolveMediaSrc("/replays/q1/r02.mp4", "studio_round");

    // Sign out clears token + revokes remaining blobs + unbinds!
    await logoutAccount();
    return {{
      boundAfterPair,
      firstReplace,
      b1,
      b2,
      tokenAfterLogout: getCompanionToken(),
      boundAfterLogout: isCompanionBound(),
      revokedBlobs: _revokedBlobs,
      mediaFetchHeaders: _fetchLog.filter(f => f.url.includes("/replays/")).map(f => f.headers),
    }};
  }})()`, sandbox);
  console.log(JSON.stringify(out));
}})();
"""
    res = _run_node(script)
    assert res["firstReplace"] == "/"
    assert res["boundAfterPair"] is True
    assert res["b1"].startswith("blob:")
    assert res["b2"].startswith("blob:")
    assert res["b1"] in res["revokedBlobs"]
    assert res["b2"] in res["revokedBlobs"]
    assert res["tokenAfterLogout"] == ""
    assert res["boundAfterLogout"] is False
    assert res["mediaFetchHeaders"][0]["X-Fightcade-Lab-Token"] == "fcl_local_tok_1"


def test_mobile_vs_desktop_and_has_companion_hosted_ux_states():
    def _eval_device(ua: str, inner_width: int, coarse: bool, max_touch: int) -> dict:
        script = f"""
const fs = require("fs");
const vm = require("vm");
const elements = Object.create(null);
function makeEl(id) {{
  if (!elements[id]) {{
    elements[id] = {{
      id, innerHTML: "", textContent: "", value: "", style: {{}}, dataset: {{}},
      classList: {{ _set: new Set(), add(...c){{c.forEach(x=>this._set.add(x));}}, remove(...c){{c.forEach(x=>this._set.delete(x));}}, toggle(c,f){{ if(f===undefined){{this._set.has(c)?this._set.delete(c):this._set.add(c);}} else if(f) this._set.add(c); else this._set.delete(c); }}, contains(c){{return this._set.has(c);}} }},
      setAttribute(){{}}, getAttribute(){{return null;}}, addEventListener(){{}}, querySelector:()=>null, querySelectorAll:()=>[],
    }};
  }}
  return elements[id];
}}
const sandbox = {{
  console,
  navigator: {{ userAgent: {json.dumps(ua)}, maxTouchPoints: {max_touch} }},
  window: {{
    innerWidth: {inner_width},
    __FC_BOOTSTRAP__: {{ mode: "hosted_web", initialRoute: "" }},
    location: {{ pathname: "/", search: "", hash: "", origin: "https://fightcadelab.com" }},
    history: {{ pushState(){{}}, replaceState(){{}}, back(){{}} }},
    addEventListener(){{}},
    matchMedia: (q) => ({{
      matches: q.includes("pointer: coarse") ? {json.dumps(coarse)} : (q.includes("max-width: 899px") ? {json.dumps(inner_width <= 899)} : false),
    }}),
  }},
  document: {{
    documentElement: {{ getAttribute: () => "dark" }},
    body: {{ classList: {{ toggle(){{}} }} }},
    getElementById: (id) => makeEl(id),
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {{}},
  }},
  HTMLVideoElement: {{ prototype: {{}} }},
  localStorage: {{ getItem: () => null, setItem(){{}}, removeItem(){{}} }},
  Date, Intl, Set, Map, Math, Number, String, Array, Object, Boolean, JSON, Promise, URLSearchParams, encodeURIComponent, decodeURIComponent,
  setTimeout: () => 0, clearTimeout: () => {{}},
  updateStatusPillUi: () => {{}},
  renderStatusPopover: () => {{}},
  _elements: elements,
}};
sandbox.window.document = sandbox.document;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync({json.dumps(str(STATE_JS))}, "utf8"), sandbox);
vm.runInContext(fs.readFileSync({json.dumps(str(HOME_JS))}, "utf8"), sandbox);
vm.runInContext(fs.readFileSync({json.dumps(str(MATCHES_JS))}, "utf8"), sandbox);

const out = vm.runInContext(`(() => {{
  const isMob = isMobileDevice();
  state.homeData = {{
    latest_match: null, recent_matches: [],
    focus_goals: {{ active: [], graduated_count: 0, max_active: 3 }},
    playlists: [], playlists_total: 0,
    pulse: {{ notes_total: 1, matchups_count: 1, untriaged_marks: 0, latest_insight: null }},
  }};
  state.companionConnected = false;
  state.companionBridge = {{ connected: false, reachable: false, install_id: null, cloud_user_id: null }};
  state.companionAccountMismatch = false;

  // Signed out
  state.auth = {{ authenticated: false, user: null, quota: null, has_byoc: false, has_companion: false }};
  renderHostedByocFunnel(false);
  const matchesSignedOut = _elements["matchList"].innerHTML;
  renderHomeWorkbench();
  const homeSignedOut = _elements["homeContent"].innerHTML;

  // Signed in, has_companion = false
  state.auth = {{ authenticated: true, user: {{ user_id: "u1", discord_username: "KenMain" }}, quota: null, has_byoc: false, has_companion: false }};
  renderHostedByocFunnel(true);
  const matchesNoComp = _elements["matchList"].innerHTML;
  renderHomeWorkbench();
  const homeNoComp = _elements["homeContent"].innerHTML;

  // Signed in, has_companion = true
  state.auth = {{ authenticated: true, user: {{ user_id: "u1", discord_username: "KenMain", has_companion: true }}, quota: null, has_byoc: false, has_companion: true }};
  renderHostedByocFunnel(true);
  const matchesWithComp = _elements["matchList"].innerHTML;
  renderHomeWorkbench();
  const homeWithComp = _elements["homeContent"].innerHTML;

  return {{ isMob, matchesSignedOut, homeSignedOut, matchesNoComp, homeNoComp, matchesWithComp, homeWithComp }};
}})()`, sandbox);
console.log(JSON.stringify(out));
"""
        return _run_node(script)

    # 1. Mobile Android device
    mob = _eval_device(
        "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/126.0 Mobile Safari/537.36",
        390,
        True,
        5,
    )
    assert mob["isMob"] is True
    # Signed-out mobile: no Windows download CTA
    assert "Looking for your replays?" in mob["matchesSignedOut"]
    assert "Sign in with Discord" in mob["matchesSignedOut"]
    assert "Download Windows Companion" not in mob["matchesSignedOut"]
    assert "Download Windows Companion" not in mob["homeSignedOut"]
    # Signed-in mobile + has_companion=false
    assert "Looking for your replays?" in mob["matchesNoComp"]
    assert "How it stays free →" in mob["matchesNoComp"]
    assert "Download Windows Companion" not in mob["matchesNoComp"]
    assert "Looking for your replays? Set up Mobile Sync →" in mob["homeNoComp"]
    assert "Download Windows Companion" not in mob["homeNoComp"]
    # Signed-in mobile + has_companion=true
    assert "Looking for your replays?" in mob["matchesWithComp"]
    assert "Windows Companion linked on your PC" in mob["matchesWithComp"]
    assert "top-right status pill" in mob["matchesWithComp"]
    assert "Mobile Replay Sync" in mob["matchesWithComp"]
    assert "Status menu" not in mob["matchesWithComp"]
    assert "desktop app" not in mob["matchesWithComp"]
    assert "Download Windows Companion" not in mob["matchesWithComp"]
    assert "Looking for your replays? Set up Mobile Sync →" in mob["homeWithComp"]
    assert "Download Windows Companion" not in mob["homeWithComp"]
    for html_chunk in (
        mob["matchesSignedOut"], mob["homeSignedOut"], mob["matchesNoComp"],
        mob["homeNoComp"], mob["matchesWithComp"], mob["homeWithComp"],
    ):
        assert "—" not in html_chunk and "&mdash;" not in html_chunk.lower()

    # 2. Narrow desktop split-screen (innerWidth: 800, Windows UA, fine pointer) MUST NOT be misclassified as mobile!
    narrow_desk = _eval_device(
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
        800,
        False,
        0,
    )
    assert narrow_desk["isMob"] is False
    # Desktop + has_companion=false -> primary Download Windows Companion
    assert "Review full matches locally on your PC" in narrow_desk["matchesNoComp"]
    assert "Download Windows Companion →" in narrow_desk["matchesNoComp"]
    assert "Download Windows Companion →" in narrow_desk["homeNoComp"]
    # Desktop + has_companion=true (offline) -> Start your Fightcade Lab Companion + Connect Companion (NOT primary download)
    assert "Start your Fightcade Lab Companion" in narrow_desk["matchesWithComp"]
    assert 'href="fightcadelab://pair">Connect Companion</a>' in narrow_desk["matchesWithComp"]
    assert "Need to reinstall?" in narrow_desk["matchesWithComp"]
    assert "Download Windows Companion" not in narrow_desk["matchesWithComp"]
    assert "Brave users: allow Shields for this site" in narrow_desk["matchesWithComp"]
    assert 'href="fightcadelab://pair">Connect Companion</a>' in narrow_desk["homeWithComp"]
    assert "Download Windows Companion" not in narrow_desk["homeWithComp"]
    for html_chunk in (
        narrow_desk["matchesNoComp"], narrow_desk["homeNoComp"],
        narrow_desk["matchesWithComp"], narrow_desk["homeWithComp"],
    ):
        assert "—" not in html_chunk and "&mdash;" not in html_chunk.lower()
