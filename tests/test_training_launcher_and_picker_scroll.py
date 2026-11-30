"""Tests for mobile tag/collection picker scroll preservation & Freeform Training Mode Launcher MVP."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request

import pytest

from fightcade_analysis.characters import PLAYABLE_ROSTER, normalize_playable_char_key
from fightcade_analysis.companion_bridge import issue_pairing_code, verify_pairing_token
from fightcade_analysis.env_config import discover_fbneo_training_dir
from fightcade_analysis.server import _FightcadeHTTPServer, make_handler
from fightcade_analysis.takeover import TakeoverManager, validate_freeform_training_payload

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "src" / "fightcade_analysis" / "web"
LUA_DIR = REPO_ROOT / "lua"
NODE_BIN = shutil.which("node")


def _run_node(script: str) -> dict:
    assert NODE_BIN, "node is required for JS VM tests"
    proc = subprocess.run(
        [NODE_BIN, "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, f"node failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


# ---------------------------------------------------------------------------
# Part 1: Mobile Tag & Collection Picker Scroll-Jump Fix
# ---------------------------------------------------------------------------

def test_picker_scroll_preservation_and_no_mobile_focus_jump() -> None:
    """Verify tag picker, collection picker, and notes tag filter preserve scrollTop without refocusing search input."""
    state_js = (WEB_DIR / "js" / "state.js").read_text(encoding="utf-8")
    notes_js = (WEB_DIR / "js" / "notes.js").read_text(encoding="utf-8")

    js = r"""
const vm = require("vm");
const fs = require("fs");

function makeEl(id = "") {
  const classes = new Set();
  const childrenMap = new Map();
  let _innerHTML = "";
  let _focusCalls = 0;
  const el = {
    id,
    value: "",
    scrollTop: 0,
    style: {},
    classList: {
      add: (...cs) => cs.forEach(c => classes.add(c)),
      remove: (...cs) => cs.forEach(c => classes.delete(c)),
      toggle: (c, force) => {
        if (force === undefined) {
          if (classes.has(c)) { classes.delete(c); return false; }
          classes.add(c); return true;
        }
        if (force) classes.add(c); else classes.delete(c);
        return Boolean(force);
      },
      contains: c => classes.has(c),
    },
    focus: () => { _focusCalls += 1; },
    get _focusCalls() { return _focusCalls; },
    set _focusCalls(v) { _focusCalls = v; },
    set innerHTML(val) {
      _innerHTML = String(val || "");
      // Simulate real browser innerHTML replacement resetting scrollTop on replaced descendants!
      for (const child of childrenMap.values()) child.scrollTop = 0;
    },
    get innerHTML() { return _innerHTML; },
    _registerChild(selector, child) { childrenMap.set(selector, child); },
    querySelector(sel) { return childrenMap.get(sel) || null; },
    querySelectorAll() { return []; },
    closest() { return null; },
    getAttribute() { return null; },
    setAttribute() {},
    addEventListener() {},
  };
  return el;
}

const byId = new Map();
function regEl(id, el) { byId.set(id, el); return el; }

const tpWrap = regEl("tpWrap_demo", makeEl("tpWrap_demo"));
const tpList = regEl("tpList_demo", makeEl("tpList_demo"));
const tpInput = regEl("tpInput_demo", makeEl("tpInput_demo"));
tpWrap._registerChild("#tpList_demo", tpList);

const cpWrap = regEl("cpWrap_demo", makeEl("cpWrap_demo"));
const colList = makeEl("colList_demo");
cpWrap._registerChild(".col-picker-list", colList);

const notesWrap = regEl("notesTagFilterWrap", makeEl("notesTagFilterWrap"));
const notesMenu = makeEl("notesMenu");
notesWrap._registerChild(".notes-tag-filter-menu", notesMenu);
regEl("notesActiveTagsRow", makeEl("notesActiveTagsRow"));

let mockIsMobile = true;
const ctx = {
  console,
  Math,
  Date,
  JSON,
  Set,
  Map,
  Array,
  Object,
  Number,
  String,
  Boolean,
  RegExp,
  URL,
  URLSearchParams,
  encodeURIComponent,
  decodeURIComponent,
  setTimeout: (fn) => { if (typeof fn === "function") fn(); return 1; },
  clearTimeout: () => {},
  requestAnimationFrame: (fn) => { if (typeof fn === "function") fn(); return 1; },
  localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
  navigator: { userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)" },
  window: {
    location: { protocol: "https:", hostname: "fightcadelab.com", origin: "https://fightcadelab.com", pathname: "/", search: "", hash: "" },
    innerWidth: 390,
    matchMedia: () => ({ matches: mockIsMobile }),
    addEventListener: () => {},
  },
  document: {
    getElementById: (id) => byId.get(id) || null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
    body: { classList: { toggle() {}, add() {}, remove() {} } },
    documentElement: { setAttribute() {} },
  },
};
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(STATE_JS_PATH, "utf8"), ctx);
vm.runInContext(fs.readFileSync(NOTES_JS_PATH, "utf8"), ctx);
ctx.toast = () => {};

// 1. Tag picker: mobile open does NOT focus search input; toggle/remove preserve scrollTop & do NOT focus input
ctx.initTagPicker("demo", ["Anti-Air"], { open: false });
ctx.toggleTagPickerMenu("demo");
const mobileOpenFocusCalls = tpInput._focusCalls;

tpList.scrollTop = 184;
ctx.toggleTagPickerTag("demo", "Footsies");
const afterToggleScrollTop = tpList.scrollTop;
const afterToggleFocusCalls = tpInput._focusCalls;

tpList.scrollTop = 142;
ctx.removeTagPickerTag("demo", "Anti-Air");
const afterRemoveScrollTop = tpList.scrollTop;
const afterRemoveFocusCalls = tpInput._focusCalls;

// Desktop open still focuses input
ctx.closeAllTagPickers();
mockIsMobile = false;
ctx.window.innerWidth = 1440;
ctx.window.matchMedia = () => ({ matches: false });
ctx.navigator.userAgent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)";
tpInput._focusCalls = 0;
ctx.toggleTagPickerMenu("demo");
const desktopOpenFocusCalls = tpInput._focusCalls;

// 2. Collection picker: refreshColPickerDom preserves .col-picker-list scrollTop
vm.runInContext(`
  state.playlists = [
    { id: "pl_1", name: "Focus One", is_focus: true, focus_status: "active", items: [] },
    { id: "pl_2", name: "Playlist Two", is_focus: false, items: [] },
  ];
  const cp = _ensureColPicker("demo");
  cp.open = true;
  cp.selectedIds = [];
  cp.item = { quark_id: "q1" };
`, ctx);
colList.scrollTop = 136;
ctx.refreshColPickerDom("demo");
const afterColRefreshScrollTop = colList.scrollTop;

// 3. Notes tag filter dropdown: renderNotesTagFilterControl preserves .notes-tag-filter-menu scrollTop
vm.runInContext(`
  state.notesTagFilterOpen = true;
  state.hubCounts = { by_tag: [{ tag: "Anti-Air", count: 3 }, { tag: "Footsies", count: 2 }] };
`, ctx);
notesMenu.scrollTop = 98;
ctx.renderNotesTagFilterControl();
const afterNotesFilterScrollTop = notesMenu.scrollTop;

console.log(JSON.stringify({
  tpWrapRendered: tpWrap.innerHTML.length > 0,
  cpWrapRendered: cpWrap.innerHTML.length > 0,
  notesWrapRendered: notesWrap.innerHTML.length > 0,
  mobileOpenFocusCalls,
  afterToggleScrollTop,
  afterToggleFocusCalls,
  afterRemoveScrollTop,
  afterRemoveFocusCalls,
  desktopOpenFocusCalls,
  afterColRefreshScrollTop,
  afterNotesFilterScrollTop,
}));
""".replace("STATE_JS_PATH", json.dumps(str(WEB_DIR / "js" / "state.js"))).replace(
        "NOTES_JS_PATH", json.dumps(str(WEB_DIR / "js" / "notes.js"))
    )

    out = _run_node(js)
    assert out["tpWrapRendered"] is True
    assert out["cpWrapRendered"] is True
    assert out["notesWrapRendered"] is True
    assert out["mobileOpenFocusCalls"] == 0
    assert out["afterToggleScrollTop"] == 184
    assert out["afterToggleFocusCalls"] == 0
    assert out["afterRemoveScrollTop"] == 142
    assert out["afterRemoveFocusCalls"] == 0
    assert out["desktopOpenFocusCalls"] == 1
    assert out["afterColRefreshScrollTop"] == 136
    assert out["afterNotesFilterScrollTop"] == 98


# ---------------------------------------------------------------------------
# Part 2: Freeform Training Mode Launcher (Roster, Lua, Backend, HTTP, UI)
# ---------------------------------------------------------------------------

def test_playable_roster_and_normalization() -> None:
    assert len(PLAYABLE_ROSTER) == 19
    names = [c["name"] for c in PLAYABLE_ROSTER]
    assert names == sorted(names)
    keys = {c["key"] for c in PLAYABLE_ROSTER}
    assert "gill" not in keys
    assert "akuma" in keys
    assert "chunli" in keys
    for entry in PLAYABLE_ROSTER:
        assert len(entry["sa_names"]) == 3
        assert entry["sa_names"][0].startswith("SA1:")
        assert entry["sa_names"][1].startswith("SA2:")
        assert entry["sa_names"][2].startswith("SA3:")

    assert normalize_playable_char_key("gouki") == "akuma"
    assert normalize_playable_char_key("Akuma") == "akuma"
    assert normalize_playable_char_key("Chun-Li") == "chunli"
    assert normalize_playable_char_key(10) == "yang"
    assert normalize_playable_char_key("14") == "akuma"

    for bad in ("gill", "gill2", 0, 15, "", "sagat"):
        with pytest.raises(ValueError):
            normalize_playable_char_key(bad)


def test_launch_training_lua_strict_51_and_packaged() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("fc_build_companion", REPO_ROOT / "packaging" / "build_companion.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert "launch_training.lua" in mod.COMPANION_LUA_FILES
    lua_path = LUA_DIR / "launch_training.lua"
    assert lua_path.is_file()
    src = lua_path.read_text(encoding="utf-8")

    # Strip Lua line comments before checking for Lua 5.3-only syntax
    code_only = "\n".join(line.split("--", 1)[0] for line in src.splitlines())
    assert "//" not in code_only, "Lua 5.3 integer division found in launch_training.lua"
    assert "<<" not in code_only and ">>" not in code_only, "Lua 5.3 bit shifts found"

    # Every playable roster key must exist in CHAR_GRID
    for entry in PLAYABLE_ROSTER:
        assert re.search(rf"\b{re.escape(entry['key'])}\s*=\s*\{{", src), f"Missing {entry['key']} in CHAR_GRID"


def test_validate_and_launch_freeform_training_engines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FC_GROUFLON_DIR", raising=False)
    monkeypatch.delenv("FC_FBNEO_TRAINING_DIR", raising=False)
    monkeypatch.delenv("FC_FBNEO_DIR", raising=False)
    monkeypatch.delenv("FC_FBNEO_EXE", raising=False)
    monkeypatch.delenv("FC_FAST_FBNEO_EXE", raising=False)
    # Prevent auto-discovery from picking up the developer's real Fightcade directory
    monkeypatch.setattr("fightcade_analysis.env_config.discover_fbneo_dir", lambda **kw: None)

    # Validation edge cases
    with pytest.raises(ValueError):
        validate_freeform_training_payload({"p1_char": "gill", "p2_char": "ryu"})
    with pytest.raises(ValueError):
        validate_freeform_training_payload({"p1_char": "akuma", "p1_sa": 4, "p2_char": "ryu"})
    with pytest.raises(ValueError):
        validate_freeform_training_payload({"game_id": "ssf2t", "p1_char": "akuma", "p2_char": "ryu"})

    fb_dir = tmp_path / "fbneo"
    fb_dir.mkdir(parents=True)
    fake_exe = fb_dir / "fcadefbneo_fast.exe"
    fake_exe.write_bytes(b"MZ")

    class FakeProc:
        def __init__(self, pid: int) -> None:
            self.pid = pid
            self.terminated = False

        def poll(self):
            return 0 if self.terminated else None

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            return 0

    launched: list[tuple[str, dict]] = []
    procs: list[FakeProc] = []

    def fake_popen(cmd, **kwargs):
        p = FakeProc(pid=4000 + len(procs))
        procs.append(p)
        launched.append((str(cmd), kwargs))
        return p

    mgr = TakeoverManager(
        data_dir=tmp_path / "data",
        fbneo_exe=fake_exe,
        popen_fn=fake_popen,
    )

    # 1. Neither Grouflon nor fbneo-training-mode installed -> standalone
    res1 = mgr.launch_freeform_training({"p1_char": "gouki", "p1_sa": 1, "p2_char": "Chun-Li", "p2_sa": 2})
    assert res1["ok"] is True
    assert res1["engine"] == "standalone"
    assert res1["p1_char"] == "akuma"
    assert res1["p2_char"] == "chunli"
    assert res1["replaced_previous"] is False
    cmd1, kw1 = launched[-1]
    assert "sfiii3nr1" in cmd1
    assert "launch_training.lua" in cmd1
    assert kw1["env"]["FC_TRAINING_P1_CHAR"] == "akuma"
    assert kw1["env"]["FC_TRAINING_P1_SA"] == "1"
    assert kw1["env"]["FC_TRAINING_P2_CHAR"] == "chunli"
    assert kw1["env"]["FC_TRAINING_P2_SA"] == "2"
    assert kw1["env"]["FC_TRAINING_ENGINE"] == "standalone"

    # 2. fbneo-training-mode installed -> fbneo_training fallback & replaces previous proc
    fb_tr = fb_dir / "fbneo-training-mode"
    fb_tr.mkdir()
    (fb_tr / "fbneo-training-mode.lua").write_text("-- stub", encoding="utf-8")
    assert discover_fbneo_training_dir(fake_exe, data_dir=tmp_path / "data") == fb_tr.resolve()

    res2 = mgr.launch_freeform_training({"p1_char": "ken", "p1_sa": 3, "p2_char": "ryu", "p2_sa": 1})
    assert res2["engine"] == "fbneo_training"
    assert res2["replaced_previous"] is True
    assert procs[0].terminated is True
    assert launched[-1][1]["env"]["FC_FBNEO_TRAINING_DIR"] == str(fb_tr.resolve())

    # 3. Grouflon installed -> preferred automatically
    g_dir = fb_dir / "3rd_training_lua-master"
    (g_dir / "src").mkdir(parents=True)
    (g_dir / "src" / "startup.lua").write_text("-- stub", encoding="utf-8")
    (g_dir / "3rd_training.lua").write_text("-- stub", encoding="utf-8")

    res3 = mgr.launch_freeform_training({"p1_char": "yang", "p1_sa": 3, "p2_char": "makoto", "p2_sa": 2})
    assert res3["engine"] == "grouflon"
    assert launched[-1][1]["env"]["FC_GROUFLON_DIR"] == str(g_dir.resolve())
    assert launched[-1][1]["env"]["FC_TRAINING_ENGINE"] == "grouflon"


def test_server_training_launch_endpoint_and_cross_origin_auth(tmp_path: Path) -> None:
    calls: list[dict] = []

    def stub_training(payload: dict) -> dict:
        req = validate_freeform_training_payload(payload)
        calls.append(req)
        return {"ok": True, "pid": 9999, "engine": "grouflon", **req}

    handler_cls = make_handler(
        tmp_path,
        auto_refresh_index=False,
        training_launcher=stub_training,
    )
    httpd = _FightcadeHTTPServer(("127.0.0.1", 0), handler_cls)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()

    try:
        base = f"http://127.0.0.1:{port}"

        # Capabilities includes can_training
        with urllib.request.urlopen(f"{base}/api/capabilities") as r:
            caps = json.loads(r.read().decode("utf-8"))
        assert "can_training" in caps

        # Loopback POST succeeds
        req = urllib.request.Request(
            f"{base}/api/training/launch",
            data=json.dumps({"p1_char": "yang", "p1_sa": 3, "p2_char": "akuma", "p2_sa": 1}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as r:
            body = json.loads(r.read().decode("utf-8"))
        assert body["ok"] is True
        assert body["p1_char"] == "yang"
        assert body["p1_sa"] == 3
        assert body["p2_char"] == "akuma"

        # Invalid char returns 400
        bad_req = urllib.request.Request(
            f"{base}/api/training/launch",
            data=json.dumps({"p1_char": "gill", "p2_char": "ryu"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(bad_req)
        assert exc_info.value.code == 400

        # Cross-origin from fightcadelab.com without pairing token -> 401
        co_unauth = urllib.request.Request(
            f"{base}/api/training/launch",
            data=json.dumps({"p1_char": "ken", "p1_sa": 3, "p2_char": "ryu", "p2_sa": 1}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Origin": "https://fightcadelab.com"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_co:
            urllib.request.urlopen(co_unauth)
        assert exc_co.value.code == 401

        # Cross-origin WITH valid pairing token -> 200
        code_info = issue_pairing_code(tmp_path)
        pair_req = urllib.request.Request(
            f"{base}/api/companion/pair",
            data=json.dumps({"code": code_info["code"], "origin": "https://fightcadelab.com"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Origin": "https://fightcadelab.com"},
            method="POST",
        )
        with urllib.request.urlopen(pair_req) as r:
            pair_res = json.loads(r.read().decode("utf-8"))
        token = pair_res["token"]
        assert verify_pairing_token(token, data_dir=tmp_path)

        co_auth = urllib.request.Request(
            f"{base}/api/training/launch",
            data=json.dumps({"p1_char": "ken", "p1_sa": 3, "p2_char": "ryu", "p2_sa": 1}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Origin": "https://fightcadelab.com",
                "X-Fightcade-Lab-Token": token,
            },
            method="POST",
        )
        with urllib.request.urlopen(co_auth) as r:
            co_body = json.loads(r.read().decode("utf-8"))
        assert co_body["ok"] is True
        assert co_body["p1_char"] == "ken"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_home_freeform_training_ui_gating_modal_and_copy() -> None:
    """Verify Training Mode button gating (desktop localWorkbench only), modal behavior, and clean copy."""
    index_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    m = re.search(r'<div id="trainingModal"[\s\S]*?<!-- SEND BUG REPORT MODAL -->', index_html)
    assert m is not None, "#trainingModal block missing in index.html"
    modal_html = m.group(0)
    assert "\u2014" not in modal_html, "No em dashes allowed in #trainingModal"
    for forbidden in ("Cloudflare", "(R2)", "Grouflon", "3rd_training"):
        assert forbidden.lower() not in modal_html.lower(), f"Forbidden term '{forbidden}' in #trainingModal"

    js = r"""
const vm = require("vm");
const fs = require("fs");

function makeEl(id = "") {
  const classes = new Set();
  const el = {
    id,
    value: "",
    innerHTML: "",
    textContent: "",
    disabled: false,
    style: {},
    classList: {
      add: (...cs) => cs.forEach(c => classes.add(c)),
      remove: (...cs) => cs.forEach(c => classes.delete(c)),
      toggle: (c, force) => {
        if (force === undefined) {
          if (classes.has(c)) { classes.delete(c); return false; }
          classes.add(c); return true;
        }
        if (force) classes.add(c); else classes.delete(c);
        return Boolean(force);
      },
      contains: c => classes.has(c),
    },
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  return el;
}

const byId = new Map();
for (const id of [
  "homeContent", "trainingModal", "trainingP1Char", "trainingP1Sa",
  "trainingP2Char", "trainingP2Sa", "trainingModalError", "btnLaunchFreeformTraining",
]) {
  byId.set(id, makeEl(id));
}
byId.get("trainingModal").classList.add("hidden");

const store = new Map();
let hosted = false;
let mobile = false;
const apiCalls = [];
const toasts = [];

const ctx = {
  console, Math, Date, JSON, Set, Map, Array, Object, Number, String, Boolean, RegExp, URL, URLSearchParams,
  encodeURIComponent, decodeURIComponent,
  setTimeout: (fn) => { if (typeof fn === "function") fn(); return 1; },
  clearTimeout: () => {},
  requestAnimationFrame: (fn) => { if (typeof fn === "function") fn(); return 1; },
  localStorage: {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
  },
  navigator: { userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64)" },
  window: {
    location: { protocol: "http:", hostname: "127.0.0.1", origin: "http://127.0.0.1:8765", pathname: "/", search: "", hash: "" },
    innerWidth: 1440,
    matchMedia: () => ({ matches: false }),
    addEventListener: () => {},
  },
  document: {
    getElementById: (id) => byId.get(id) || null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
    body: { classList: { toggle() {}, add() {}, remove() {} } },
    documentElement: { setAttribute() {} },
  },
};
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(STATE_JS_PATH, "utf8"), ctx);
vm.runInContext(fs.readFileSync(HOME_JS_PATH, "utf8"), ctx);

ctx.toast = (msg) => toasts.push(String(msg));
ctx.isHostedMode = () => hosted;
ctx.isMobileDevice = () => mobile;
ctx.api = async (url, opts = {}) => {
  apiCalls.push({ url, opts });
  return { ok: true, pid: 1234, engine: "grouflon", interactive_desktop: true };
};

const isWorkbenchPath = ctx._isWorkbenchApiPath("/api/training/launch");

// 1. Desktop localWorkbench with latest match -> button visible
vm.runInContext(`
  state.homeData = {
    username: "Blankas_Balls",
    latest_match: {
      quark_id: "q123",
      status: "ready",
      self_char: "Yang",
      opp_char: "Chun-Li",
      self_name: "Blankas_Balls",
      opp_name: "Opp",
      perspective: 1,
    },
    recent_matches: [
      { quark_id: "q122", status: "ready", self_char: "Yang", opp_char: "Ken" },
    ],
    focus_goals: { active: [], graduated_count: 0, max_active: 3 },
    playlists: [],
    pulse: {},
  };
`, ctx);
hosted = false;
mobile = false;
ctx.renderHomeWorkbench();
const htmlDesktopLocal = byId.get("homeContent").innerHTML;

// 2. Hosted offline (unbound Companion) -> button hidden
hosted = true;
mobile = false;
vm.runInContext(`
  state.auth = { authenticated: true, user: { discord_username: "Blankas" } };
  state.companionReachable = false;
  state.companionToken = "";
`, ctx);
ctx.renderHomeWorkbench();
const htmlHostedOffline = byId.get("homeContent").innerHTML;

// 3. Mobile device -> button hidden even if local flag toggled
hosted = false;
mobile = true;
ctx.renderHomeWorkbench();
const htmlMobile = byId.get("homeContent").innerHTML;

// 4. Open modal -> defaults P1 to most-played char (yang), populates 19 chars, swaps sides, launches & persists prefs
hosted = false;
mobile = false;
ctx.openFreeformTrainingModal();
const defaultP1 = byId.get("trainingP1Char").value;
const defaultP2 = byId.get("trainingP2Char").value;
const p1OptionCount = (byId.get("trainingP1Char").innerHTML.match(/<option /g) || []).length;
const p1SaHtmlBefore = byId.get("trainingP1Sa").innerHTML;

byId.get("trainingP1Sa").value = "3";
byId.get("trainingP2Sa").value = "2";
ctx.swapFreeformTrainingSides();
const swappedP1 = byId.get("trainingP1Char").value;
const swappedP1Sa = byId.get("trainingP1Sa").value;
const swappedP2 = byId.get("trainingP2Char").value;
const swappedP2Sa = byId.get("trainingP2Sa").value;

(async () => {
  await ctx.launchFreeformTraining();
  const savedPrefs = JSON.parse(store.get("fc_freeform_training_prefs") || "{}");
  console.log(JSON.stringify({
    isWorkbenchPath,
    hasBtnDesktopLocal: htmlDesktopLocal.includes("btnHomeTrainingMode"),
    hasBtnHostedOffline: htmlHostedOffline.includes("btnHomeTrainingMode"),
    hasBtnMobile: htmlMobile.includes("btnHomeTrainingMode"),
    defaultP1,
    defaultP2,
    p1OptionCount,
    p1SaHasSeiei: p1SaHtmlBefore.includes("Enbu") && p1SaHtmlBefore.includes("Tenshin Senkyutai"),
    swappedP1,
    swappedP1Sa,
    swappedP2,
    swappedP2Sa,
    apiCalls,
    savedPrefs,
    toasts,
    modalHiddenAfterLaunch: byId.get("trainingModal").classList.contains("hidden"),
  }));
})();
""".replace("STATE_JS_PATH", json.dumps(str(WEB_DIR / "js" / "state.js"))).replace(
        "HOME_JS_PATH", json.dumps(str(WEB_DIR / "js" / "home.js"))
    )

    out = _run_node(js)
    assert out["isWorkbenchPath"] is True
    assert out["hasBtnDesktopLocal"] is True
    assert out["hasBtnHostedOffline"] is False
    assert out["hasBtnMobile"] is False
    assert out["defaultP1"] == "yang"
    assert out["defaultP2"] == "chunli"
    assert out["p1OptionCount"] == 19
    assert out["p1SaHasSeiei"] is True
    assert out["swappedP1"] == "chunli"
    assert out["swappedP1Sa"] == "2"
    assert out["swappedP2"] == "yang"
    assert out["swappedP2Sa"] == "3"
    assert len(out["apiCalls"]) == 1
    assert out["apiCalls"][0]["url"] == "/api/training/launch"
    sent_body = json.loads(out["apiCalls"][0]["opts"]["body"])
    assert sent_body == {"game_id": "sfiii3nr1", "p1_char": "chunli", "p1_sa": 2, "p2_char": "yang", "p2_sa": 3}
    assert out["savedPrefs"] == {"p1_char": "chunli", "p1_sa": 2, "p2_char": "yang", "p2_sa": 3}
    assert out["modalHiddenAfterLaunch"] is True
    assert any("Launched Training: Chun-Li (SA2) vs Yang (SA3)" in t for t in out["toasts"])
    assert all("\u2014" not in t for t in out["toasts"])
