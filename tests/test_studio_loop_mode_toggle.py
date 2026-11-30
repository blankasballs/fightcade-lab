"""Tests for Unified Loop Input Mode Toggle (Handles <-> Single-Button A-B Tap)."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess


REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "src" / "fightcade_analysis" / "web"
WEB_JS_DIR = WEB_DIR / "js"


def _run_node_vm_test(script: str) -> str:
    env = dict(os.environ)
    env["STATE_JS"] = str(WEB_JS_DIR / "state.js")
    env["STUDIO_JS"] = str(WEB_JS_DIR / "studio.js")
    env["APP_JS"] = str(WEB_JS_DIR / "app.js")
    proc = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=20,
    )
    assert proc.returncode == 0, f"Node VM test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return proc.stdout


def test_loop_mode_toggle_persistence_hittest_and_3_tap_cycle() -> None:
    """Verify mode default/persistence, _hitTestTimelineLoop disable, loop preservation across toggles,
    full 3-tap cycle (forward, reverse auto-swap, MIN_LOOP_FRAMES clamp, clear), and resets/Escape."""
    harness = r"""
const vm = require("vm");
const fs = require("fs");

const stateSrc = fs.readFileSync(process.env.STATE_JS, "utf8");
const studioSrc = fs.readFileSync(process.env.STUDIO_JS, "utf8");
const appSrc = fs.readFileSync(process.env.APP_JS, "utf8");

function makeClassList(initial = []) {
  const set = new Set(initial);
  return {
    add(...cs) { cs.forEach(c => set.add(c)); },
    remove(...cs) { cs.forEach(c => set.delete(c)); },
    toggle(c, force) {
      if (force === undefined) {
        if (set.has(c)) { set.delete(c); return false; }
        set.add(c); return true;
      }
      if (force) set.add(c); else set.delete(c);
      return Boolean(force);
    },
    contains(c) { return set.has(c); },
  };
}

function makeEl(id, initialClasses = []) {
  const attrs = new Map();
  return {
    id,
    textContent: "",
    innerHTML: "",
    value: "",
    style: { cursor: "" },
    dataset: {},
    classList: makeClassList(initialClasses),
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.has(k) ? attrs.get(k) : null; },
    addEventListener() {},
    querySelector() { return null; },
    querySelectorAll() { return []; },
  };
}

const storage = new Map();
const docListeners = new Map();
const els = new Map();
[
  ["btnLoopModeSlider", ["loop-mode-btn", "active"]],
  ["btnLoopModeTap", ["loop-mode-btn"]],
  ["btnTapLoop", ["sm", "tap-loop-btn", "hidden"]],
  ["composerHint", ["composer-hint"]],
  ["practiceLoopBar", ["practice-loop-bar", "hidden"]],
  ["rangeStatus", ["range-readout"]],
  ["btnPreviewLoop", ["sm", "loop-preview-btn"]],
  ["composerAnchor", ["pill"]],
  ["proSearchRangePill", ["pill"]],
  ["frameReadout", []],
  ["frameHud", []],
  ["playBtn", []],
  ["btnPlay", []],
  ["btnPlayPause", []],
  ["composerCard", ["hidden"]],
  ["sidebarNewMomentRow", []],
  ["notesList", []],
  ["otherRoundsHint", ["hidden"]],
  ["studioNextRoundOverlay", ["hidden"]],
  ["graduatedModal", ["hidden"]],
  ["playlistModal", ["hidden"]],
  ["addToPlModal", ["hidden"]],
  ["companionModal", ["hidden"]],
  ["reportModal", ["hidden"]],
  ["bugReportModal", ["hidden"]],
  ["trainingModal", ["hidden"]],
  ["termsModal", ["hidden"]],
  ["shareBundleModal", ["hidden"]],
  ["byocModal", ["hidden"]],
].forEach(([id, cls]) => els.set(id, makeEl(id, cls)));

const drawCalls = [];
const mockCanvasCtx = {
  fillStyle: "",
  strokeStyle: "",
  lineWidth: 1,
  font: "",
  textAlign: "",
  textBaseline: "",
  save() {},
  restore() {},
  clearRect() {},
  fillRect() {},
  beginPath() {},
  moveTo() {},
  lineTo() {},
  arc() {},
  arcTo() {},
  quadraticCurveTo() {},
  closePath() {},
  fill() {},
  stroke() {},
  setLineDash() {},
  fillText(txt, x, y) { drawCalls.push({ fn: "fillText", txt, x, y }); },
};

const timelineCanvas = makeEl("timelineCanvas");
timelineCanvas.width = 860;
timelineCanvas.height = 128;
timelineCanvas.getContext = () => mockCanvasCtx;
timelineCanvas.getBoundingClientRect = () => ({ left: 0, top: 0, width: 860, height: 128 });
els.set("timelineCanvas", timelineCanvas);

const roundVideo = makeEl("roundVideo");
roundVideo.paused = true;
roundVideo.currentTime = 0;
roundVideo.duration = 30;
roundVideo.playbackRate = 1;
roundVideo.readyState = 2;
roundVideo.muted = false;
roundVideo.volume = 0.7;
roundVideo.playCalls = 0;
roundVideo.play = function play() {
  this.playCalls += 1;
  this.paused = false;
  return Promise.resolve();
};
roundVideo.pause = function pause() {
  this.paused = true;
};
roundVideo.load = function load() {};
els.set("roundVideo", roundVideo);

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
  setTimeout() { return 1; },
  clearTimeout() {},
  setInterval() { return 1; },
  clearInterval() {},
  requestAnimationFrame() { return 1; },
  cancelAnimationFrame() {},
  HTMLVideoElement: { prototype: {} },
  localStorage: {
    getItem(k) { return storage.has(k) ? storage.get(k) : null; },
    setItem(k, v) { storage.set(k, String(v)); },
    removeItem(k) { storage.delete(k); },
  },
  history: {
    replaceState() {},
    pushState() {},
    back() {},
  },
  window: {
    innerWidth: 1280,
    innerHeight: 800,
    scrollY: 0,
    scrollTo() {},
    addEventListener() {},
    matchMedia() { return { matches: false, addEventListener() {}, addListener() {} }; },
    location: { hash: "", pathname: "/", search: "", origin: "http://localhost:8765" },
    history: { replaceState() {}, pushState() {}, back() {} },
  },
  document: {
    documentElement: {
      clientWidth: 1280,
      clientHeight: 800,
      getAttribute() { return "dark"; },
      setAttribute() {},
    },
    body: { classList: makeClassList(), contains() { return true; } },
    getElementById(id) { return els.get(id) || null; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    addEventListener(ev, fn) {
      if (!docListeners.has(ev)) docListeners.set(ev, []);
      docListeners.get(ev).push(fn);
    },
  },
  // No-op stubs for app.js boot so initApp doesn't hit network
  loadCapabilities: () => Promise.resolve(),
  loadAuthState: () => Promise.resolve(),
  loadFocusGoals: () => Promise.resolve(),
  loadPlaylists: () => Promise.resolve(),
  loadHubNotes: () => Promise.resolve(),
  loadHomeWorkbench: () => Promise.resolve(),
  loadMatches: () => Promise.resolve(),
  renderOverlayFrame() {},
  drawOverlayOnCanvas() {},
  updateStatusPillUi() {},
  closeStatusPopover() {},
  closeAccountMenu() {},
  syncThemeUi() {},
  renderMatchAndRoundTabs() {},
  renderEventChips() {},
  renderNotesList() {},
  renderStudioSetMetaCard() {},
  syncTimelineLegendState() {},
  loadRoundOverlay() {},
};
ctx.globalThis = ctx;

vm.createContext(ctx);
vm.runInContext(stateSrc, ctx);
vm.runInContext(studioSrc, ctx);
// Evaluate app.js without triggering async boot routing
vm.runInContext(appSrc.replace(/\binitApp\(\);\s*$/, ""), ctx);
// Stub unrelated DOM-heavy renderers called by loadRound()
ctx.renderMatchAndRoundTabs = () => {};
ctx.renderEventChips = () => {};
ctx.renderNotesList = () => {};
ctx.updateTimelineLegend = () => {};
ctx.loadRoundOverlay = () => {};

// Seed a realistic round (1000..2800 gf, 1800 frames @ 60fps = 30.0s)
vm.runInContext(`
  state.activeView = "studio";
  state.activeManifest = {
    quark_id: "1795999000001-1234",
    perspective: 1,
    rounds: [{
      round_id: 1,
      match_id: 1,
      start_gf: 1000,
      end_gf: 2800,
      frame_count: 1801,
      fps: 60,
      duration_s: 30.0,
      video_url: "/replays/q1/r01.mp4",
      hp_curve: [[0, 1, 1], [1800, 0.5, 0]],
      markers: [],
    }],
  };
  state.activeRoundIdx = 0;
`, ctx);

function assert(cond, msg) {
  if (!cond) throw new Error("ASSERTION FAILED: " + msg);
}

// 1. Default mode is "slider"; switching to "tap" persists in localStorage, disables hit-test, preserves active loop
assert(vm.runInContext("state.loopInputMode", ctx) === "slider", "Default loopInputMode should be slider");
assert(els.get("btnTapLoop").classList.contains("hidden"), "btnTapLoop should be hidden in slider mode");

// Create an active loop [1300..1510] (3.5s) in slider mode
vm.runInContext("state.rangeStartGf = 1300; state.rangeEndGf = 1510; updateRangeBanner();", ctx);
// Hit-test near start edge x1 = (300/1800)*860 = 143.33 -> should return "start" in slider mode
const hitSlider = vm.runInContext("_hitTestTimelineLoop({ clientX: 143, clientY: 60 })", ctx);
assert(hitSlider === "start", "Expected start hit in slider mode, got " + hitSlider);

// Switch to tap mode -> persists, preserves rangeStartGf/rangeEndGf, disables hit-test, updates button + composer hint
vm.runInContext("setLoopInputMode('tap');", ctx);
assert(storage.get("fc_loop_input_mode") === "tap", "Expected fc_loop_input_mode='tap' in localStorage");
assert(vm.runInContext("state.rangeStartGf === 1300 && state.rangeEndGf === 1510", ctx), "Loop should be preserved across mode toggle");
assert(vm.runInContext("_hitTestTimelineLoop({ clientX: 143, clientY: 60 })", ctx) === null, "_hitTestTimelineLoop must return null in tap mode");
assert(!els.get("btnTapLoop").classList.contains("hidden"), "btnTapLoop must be visible in tap mode");
assert(els.get("btnTapLoop").classList.contains("is-active"), "btnTapLoop must show is-active when loop is preserved");
assert(els.get("btnTapLoop").textContent === "Loop 3.5s ×", "Expected 'Loop 3.5s ×', got " + els.get("btnTapLoop").textContent);
assert(els.get("composerHint").textContent.includes("Start/End Loop"), "Expected tap composer hint");
assert(drawCalls.some(c => c.txt === "A") && drawCalls.some(c => c.txt === "B"), "Expected A/B badges drawn in tap mode");

// 2. Tap 3 (Clear active loop) -> Idle
vm.runInContext("handleTapLoopButton();", ctx);
assert(vm.runInContext("state.rangeStartGf === null && state.rangeEndGf === null", ctx), "Tap 3 should clear active loop");
assert(els.get("btnTapLoop").textContent === "Start Loop", "Expected 'Start Loop' after clear, got " + els.get("btnTapLoop").textContent);
assert(!els.get("btnTapLoop").classList.contains("is-active"), "is-active should be cleared");

// 3. Tap 1 (Idle -> Pending A-pin at 5.0s = gf 1300) without forcing pause
roundVideo.paused = false;
roundVideo.currentTime = 5.0; // offset 300 -> gf 1300
drawCalls.length = 0;
vm.runInContext("handleTapLoopButton();", ctx);
assert(vm.runInContext("state.loopPendingStartGf", ctx) === 1300, "Tap 1 should set loopPendingStartGf=1300");
assert(vm.runInContext("state.rangeStartGf === null && state.rangeEndGf === null", ctx), "Tap 1 must NOT lock range yet");
assert(!roundVideo.paused, "Tap 1 must NOT force video pause");
assert(els.get("btnTapLoop").textContent === "Set Loop End", "Expected 'Set Loop End', got " + els.get("btnTapLoop").textContent);
assert(els.get("btnTapLoop").classList.contains("is-marking"), "Expected .is-marking on Tap 1");
assert(drawCalls.some(c => c.txt === "A"), "Expected A badge drawn during pending mark");

// 4. Tap 2 (Lock B at 8.5s = gf 1510 -> 3.5s loop, immediately invokes startLoopPreview())
roundVideo.currentTime = 8.5; // offset 510 -> gf 1510
const playsBefore = roundVideo.playCalls;
vm.runInContext("handleTapLoopButton();", ctx);
assert(vm.runInContext("state.loopPendingStartGf === null", ctx), "Tap 2 must clear loopPendingStartGf");
assert(vm.runInContext("state.rangeStartGf === 1300 && state.rangeEndGf === 1510", ctx), "Tap 2 should lock [1300..1510]");
assert(vm.runInContext("state.loopPreviewActive === true", ctx), "Tap 2 must start loop preview");
assert(roundVideo.playCalls > playsBefore, "Tap 2 must invoke video.play() via startLoopPreview()");
assert(els.get("btnTapLoop").classList.contains("is-active"), "Tap 2 must set .is-active");
assert(!els.get("btnTapLoop").classList.contains("is-marking"), "Tap 2 must clear .is-marking");
assert(els.get("btnTapLoop").textContent === "Loop 3.5s ×", "Expected 'Loop 3.5s ×', got " + els.get("btnTapLoop").textContent);

// 5. Reverse Tap 2 (B < A) auto-swaps cleanly
vm.runInContext("clearRange();", ctx);
roundVideo.currentTime = 10.0; // gf 1600
vm.runInContext("handleTapLoopButton();", ctx);
roundVideo.currentTime = 7.0;  // gf 1420
vm.runInContext("handleTapLoopButton();", ctx);
assert(vm.runInContext("state.rangeStartGf === 1420 && state.rangeEndGf === 1600", ctx), "Reverse B < A must auto-swap to [1420..1600]");

// 6. Same-frame Tap 2 (B == A) enforces MIN_LOOP_FRAMES
vm.runInContext("clearRange();", ctx);
roundVideo.currentTime = 6.0; // gf 1360
vm.runInContext("handleTapLoopButton();", ctx);
vm.runInContext("handleTapLoopButton();", ctx);
const expectedMinLoop = vm.runInContext("MIN_LOOP_FRAMES", ctx);
const minSpanRes = vm.runInContext("state.rangeEndGf - state.rangeStartGf", ctx);
assert(minSpanRes === expectedMinLoop, "Same-frame Tap 2 must enforce MIN_LOOP_FRAMES=" + expectedMinLoop + ", got " + minSpanRes);

// 7. Hygiene & Resets: clearRange(), loadRound(), setLoopInputMode('slider'), Escape, and L shortcut
vm.runInContext("clearRange();", ctx);
roundVideo.currentTime = 4.0;
vm.runInContext("handleTapLoopButton();", ctx);
assert(vm.runInContext("state.loopPendingStartGf !== null", ctx), "Pending pin should exist before Escape");

// Dispatch Escape keydown -> cancels pending A-pin cleanly without closing anything
let escPrevented = false;
for (const fn of (docListeners.get("keydown") || [])) {
  fn({ key: "Escape", target: { tagName: "BODY" }, preventDefault() { escPrevented = true; } });
}
assert(escPrevented, "Escape should call preventDefault when cancelling pending A-pin");
assert(vm.runInContext("state.loopPendingStartGf === null", ctx), "Escape must clear loopPendingStartGf");
assert(els.get("btnTapLoop").textContent === "Start Loop", "Button must return to 'Start Loop' after Escape");

// Dispatch 'l' shortcut in tap mode -> drops pending A-pin
for (const fn of (docListeners.get("keydown") || [])) {
  fn({ key: "l", target: { tagName: "BODY" }, preventDefault() {} });
}
assert(vm.runInContext("state.loopPendingStartGf !== null", ctx), "Shortcut 'l' in tap mode must trigger handleTapLoopButton()");

// Switching back to slider clears pending A-pin & updates hint
vm.runInContext("setLoopInputMode('slider');", ctx);
assert(vm.runInContext("state.loopPendingStartGf === null", ctx), "Switching to slider must clear loopPendingStartGf");
assert(els.get("btnTapLoop").classList.contains("hidden"), "btnTapLoop must hide in slider mode");
assert(els.get("composerHint").textContent.includes("Drag timeline handles"), "Expected slider composer hint");

// loadRound() clears pending A-pin
vm.runInContext("setLoopInputMode('tap'); handleTapLoopButton();", ctx);
assert(vm.runInContext("state.loopPendingStartGf !== null", ctx), "Pending pin should exist before loadRound");
vm.runInContext("loadRound(0);", ctx);
assert(vm.runInContext("state.loopPendingStartGf === null", ctx), "loadRound() must clear loopPendingStartGf");

console.log("LOOP_MODE_TOGGLE_OK");
"""
    out = _run_node_vm_test(harness)
    assert "LOOP_MODE_TOGGLE_OK" in out


def test_loop_mode_html_and_js_static_hygiene() -> None:
    """Verify required DOM IDs exist, are never gated on isMobileDevice(), and contain zero em dashes."""
    index_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    studio_js = (WEB_JS_DIR / "studio.js").read_text(encoding="utf-8")

    for dom_id in ("loopModeToggle", "btnLoopModeSlider", "btnLoopModeTap", "btnTapLoop", "composerHint"):
        assert f'id="{dom_id}"' in index_html, f"Missing id={dom_id} in index.html"

    # Extract timeline-footer snippet and confirm zero em dashes
    footer_start = index_html.index('<div class="timeline-footer">')
    footer_end = index_html.index('<div id="eventChips"', footer_start)
    footer_html = index_html[footer_start:footer_end]
    assert "—" not in footer_html, "User-facing timeline-footer HTML must not contain em dashes"

    # Ensure syncLoopInputModeUi & setLoopInputMode are NOT gated on isMobileDevice / isMobileMode
    fn_start = studio_js.index("function setLoopInputMode(")
    fn_end = studio_js.index("function startLoopPreview(", fn_start)
    loop_mode_block = studio_js[fn_start:fn_end]
    assert "isMobileDevice" not in loop_mode_block
    assert "isMobileMode" not in loop_mode_block
    assert "—" not in loop_mode_block
