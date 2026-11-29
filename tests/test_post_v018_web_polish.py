"""Regression tests for post-v0.1.8 web & cloud polish pass:
- Tab-switch layout jump fix (`scrollbar-gutter: stable` + `.hub-note-card` padding)
- Legacy `#modeBadge` removal
- 3-layer Companion-only endpoint guardrail (`_COMPANION_ONLY_API_PREFIXES` + offline `#shareBundleModal`)
- Variant B animated navbar processing logo (`.brand-fx-svg` + `.brand.is-processing` trigger)
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "src" / "fightcade_analysis" / "web"
INDEX_HTML = WEB_DIR / "index.html"
STYLES_CSS = WEB_DIR / "styles.css"
STATE_JS = WEB_DIR / "js" / "state.js"
STATUS_POP_JS = WEB_DIR / "js" / "status_popover.js"
APP_JS = WEB_DIR / "js" / "app.js"


def test_layout_jump_modebadge_removal_and_variant_b_logo_markup():
    html = INDEX_HTML.read_text(encoding="utf-8")
    css = STYLES_CSS.read_text(encoding="utf-8")
    app_js = APP_JS.read_text(encoding="utf-8")
    state_js = STATE_JS.read_text(encoding="utf-8")

    # Part 2: scrollbar-gutter + .hub-note-card padding alignment
    assert "scrollbar-gutter: stable;" in css
    assert "padding: 14px 16px;" in css[css.index(".hub-note-card {") : css.index(".hub-note-card {") + 220]

    # Part 3: #modeBadge completely removed
    assert "modeBadge" not in html
    assert ".mode-badge" not in css
    assert "modeBadge" not in app_js
    assert "modeBadge" not in state_js

    # Part 5: Variant B inline SVG markup & zero-idle CSS
    assert 'class="brand-logo-wrap"' in html
    assert 'class="brand-fx-svg"' in html
    assert 'id="brandCrtClip"' in html
    assert 'id="brandFlaskClip"' in html
    assert 'id="brandCrtHalo"' in html
    assert html.count('class="brand-boil ') == 9
    assert html.count('class="brand-pop ') == 4

    assert ".brand.is-processing .brand-fx-svg" in css
    assert "animation: brandCrtPowerOn 0.55s ease-out 1 forwards;" in css
    assert "@media (prefers-reduced-motion: reduce)" in css


def test_companion_only_guardrail_offline_share_modal_and_processing_logo_trigger_in_node():
    script = (
        f"""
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
      }},
      setAttribute(k, v) {{ this._attrs[k] = String(v); }},
      getAttribute(k) {{ return this._attrs[k]; }},
      removeAttribute(k) {{ delete this._attrs[k]; }},
      appendChild() {{}},
      addEventListener() {{}},
      querySelector: () => null,
      querySelectorAll: () => [],
    }};
  }}
  return elements[id];
}}

const brandEl = makeEl("brandLink");
let fetchCalls = [];
let mockMobile = false;
const store = Object.create(null);

const sandbox = {{
  console,
  window: {{
    innerWidth: 1280,
    __FC_BOOTSTRAP__: {{ mode: "hosted_web", initialRoute: "" }},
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
    querySelector: (sel) => sel === ".brand" ? brandEl : null,
    querySelectorAll: () => [],
    addEventListener() {{}},
    createElement: (tag) => makeEl("el_" + tag + "_" + Math.random()),
  }},
  navigator: {{ userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64)" }},
  localStorage: {{
    getItem: (k) => (k in store ? store[k] : null),
    setItem: (k, v) => {{ store[k] = String(v); }},
    removeItem: (k) => {{ delete store[k]; }},
  }},
  fetch: async (url, opts) => {{
    fetchCalls.push({{ url: String(url), method: (opts && opts.method) || "GET", body: opts && opts.body }});
    return {{
      ok: true,
      status: 200,
      json: async () => ({{ ok: true, moment: {{ id: "cm_1", share_token: "s_new", share_url: "https://fightcadelab.com/m/s_new", visibility: "unlisted", shared_caption: "Updated", include_note_on_share: true, hide_player_names: false }} }}),
    }};
  }},
  Date, Intl, Set, Map, Math, Number, String, Array, Object, Boolean, JSON, Promise, URLSearchParams, encodeURIComponent, decodeURIComponent,
  setInterval: () => 1, clearInterval() {{}}, setTimeout: () => 0, clearTimeout() {{}},
  requestAnimationFrame: (fn) => fn(),
  _getMockMobile: () => mockMobile,
  _setMockMobile: (v) => {{ mockMobile = Boolean(v); }},
  _elements: elements,
  _brandEl: brandEl,
  _fetchCalls: fetchCalls,
}};
sandbox.window.document = sandbox.document;
vm.createContext(sandbox);

vm.runInContext(fs.readFileSync({json.dumps(str(STATE_JS))}, "utf8"), sandbox);
vm.runInContext(fs.readFileSync({json.dumps(str(STATUS_POP_JS))}, "utf8"), sandbox);
"""
        + r"""
vm.runInContext(`
isMobileDevice = () => _getMockMobile();

(async () => {
  // 1. Client transport guardrail: Companion-only paths fail fast without hitting fetch when unbound
  state.auth = { authenticated: true, user: { user_id: "u1", discord_username: "Alice" } };
  state.companionConnected = false;
  setCompanionToken("");

  const guardedPaths = [
    "/api/share/publish",
    "/api/takeover",
    "/api/matches/process",
    "/api/matches/refresh",
    "/api/queue/scan",
    "/api/watcher/pause",
    "/api/onboarding",
    "/api/companion/update",
  ];
  const guardedErrors = {};
  for (const p of guardedPaths) {
    try {
      await api(p, { method: "POST", body: "{}" });
      guardedErrors[p] = { ok: true };
    } catch (e) {
      guardedErrors[p] = { code: e.code || "", status: e.status || 0, message: e.message || "" };
    }
  }
  const fetchCountAfterGuarded = _fetchCalls.length;

  // 2. Offline Share Moment modal: unpublished desktop vs mobile vs already-shared cloud-only management
  state.shareModal = {
    item: { id: "m1", quark_id: "q1", round_id: 1, note: "Test note" },
    caption: "",
    includeNote: false,
    hideNames: false,
    busy: false,
    busyAction: "",
    downloading: false,
    error: "",
  };
  _setMockMobile(false);
  renderShareModal();
  const offlineUnpubDesktopHtml = _elements["shareBundleBody"].innerHTML;

  _setMockMobile(true);
  renderShareModal();
  const offlineUnpubMobileHtml = _elements["shareBundleBody"].innerHTML;
  _setMockMobile(false);

  // Already-shared moment in unbound mode supports Copy, Save & Update Link (cloudOnly PATCH), Rotate, Revoke
  state.shareModal = {
    item: {
      id: "m_shared",
      cloud_moment_id: "cm_1",
      cloud_visibility: "unlisted",
      cloud_share_url: "https://fightcadelab.com/m/s_old",
      shared_caption: "Old caption",
      include_note_on_share: false,
      hide_player_names: false,
    },
    caption: "Updated",
    includeNote: true,
    hideNames: false,
    busy: false,
    busyAction: "",
    downloading: false,
    error: "",
  };
  renderShareModal();
  const offlineSharedHtml = _elements["shareBundleBody"].innerHTML;
  await publishActiveShareMoment(true);
  const saveCalls = _fetchCalls.slice();

  // 3. Variant B .brand.is-processing trigger strictness
  const procStates = {};
  const checkProc = (bound, watcher, jobs) => {
    state.companionConnected = bound;
    if (bound) setCompanionToken("fcl_tok"); else setCompanionToken("");
    state.capabilities = { mode: "hosted_web", has_cloud_token: true, environment: { fbneo_found: true, rom_found: true, ffmpeg_found: true } };
    state.watcher = watcher || { running: true, phase: "idle" };
    state.jobs = jobs || [];
    updateStatusPillUi();
    return _brandEl.classList.contains("is-processing");
  };
  procStates.offline = checkProc(false, { running: false, phase: "scanning" }, [{ state: "running" }]);
  procStates.boundIdle = checkProc(true, { running: true, phase: "idle" }, []);
  procStates.boundInMatch = checkProc(true, { running: true, phase: "in_match" }, []);
  procStates.boundPaused = checkProc(true, { running: true, paused: true, phase: "paused" }, []);
  procStates.boundScanning = checkProc(true, { running: true, phase: "scanning" }, []);
  procStates.boundWaitingReplay = checkProc(true, { running: true, phase: "waiting_replay" }, []);
  procStates.boundActiveJob = checkProc(true, { running: true, phase: "idle" }, [{ state: "running", progress_done: 1, progress_total: 3 }]);

  console.log(JSON.stringify({
    guardedErrors,
    fetchCountAfterGuarded,
    offlineUnpubDesktopHtml,
    offlineUnpubMobileHtml,
    offlineSharedHtml,
    saveCalls,
    procStates,
  }));
})();
`, sandbox);
"""
    )

    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, f"Node error: {proc.stderr}\nStdout: {proc.stdout}"
    res = json.loads(proc.stdout.strip())

    # 1. All Companion-only endpoints fail fast with zero network fetches
    assert res["fetchCountAfterGuarded"] == 0
    for path, err in res["guardedErrors"].items():
        assert err["code"] == "companion_required", f"{path} missing companion_required: {err}"
        assert "Windows Companion" in err["message"]
        assert "—" not in err["message"]

    # 2. Offline Share Moment modal
    assert "Create Share Link" not in res["offlineUnpubDesktopHtml"]
    assert "Download MP4 locally" not in res["offlineUnpubDesktopHtml"]
    assert 'href="fightcadelab://pair">Connect Companion</a>' in res["offlineUnpubDesktopHtml"]
    assert "—" not in res["offlineUnpubDesktopHtml"]

    assert "Create share clips from your Windows PC" in res["offlineUnpubMobileHtml"]
    assert "Create Share Link" not in res["offlineUnpubMobileHtml"]
    assert "Download Windows Companion" not in res["offlineUnpubMobileHtml"]
    assert "—" not in res["offlineUnpubMobileHtml"]

    assert "Copy Link" in res["offlineSharedHtml"]
    assert "Save &amp; Update Link" in res["offlineSharedHtml"]
    assert "Rotate Link" in res["offlineSharedHtml"]
    assert "Revoke Link" in res["offlineSharedHtml"]
    assert "Download MP4 locally" not in res["offlineSharedHtml"]
    assert len(res["saveCalls"]) == 1
    assert res["saveCalls"][0]["url"] == "/api/moments/cm_1"
    assert res["saveCalls"][0]["method"] == "PATCH"

    # 3. Variant B .brand.is-processing strict trigger
    ps = res["procStates"]
    assert ps["offline"] is False
    assert ps["boundIdle"] is False
    assert ps["boundInMatch"] is False
    assert ps["boundPaused"] is False
    assert ps["boundScanning"] is True
    assert ps["boundWaitingReplay"] is True
    assert ps["boundActiveJob"] is True
