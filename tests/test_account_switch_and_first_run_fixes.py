"""Regression tests for P0 Account-Switch, First-Run Sync Desync, Re-Pair Hydration, 401 Unbind, Bug-Report Fallback, and Non-OK Fightcade API."""

from __future__ import annotations

import json
import os
import subprocess
import threading
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest

from fightcade_analysis.cloud_sync import _load_sync_state, _save_sync_state, record_local_tombstone, reset_sync_cursor
from fightcade_analysis.companion_bridge import complete_pairing, issue_pairing_code
from fightcade_analysis.fetch_replays import fetch_quarks
from fightcade_analysis.server import create_server

WEB_DIR = Path(__file__).resolve().parents[1] / "src" / "fightcade_analysis" / "web"


def test_complete_pairing_account_switched_and_reset_sync_cursor(tmp_path: Path) -> None:
    # Seed a sync cursor and tombstone from User A
    _save_sync_state(
        {"last_sync_at": "2026-11-28T10:00:00.000Z", "tombstones": {"moment": {}, "playlist": {}}},
        tmp_path,
    )
    record_local_tombstone("moment", "ann_old_1", tmp_path, cloud_id="m_old_1")

    # 1. First pairing with User A -> account_switched is False
    c1 = issue_pairing_code(tmp_path)["code"]
    r1 = complete_pairing(c1, origin="https://fightcadelab.com", cloud_user_id="user_A", data_dir=tmp_path)
    assert r1["account_switched"] is False
    assert r1["cloud_user_id"] == "user_A"

    # 2. Re-pairing same User A -> account_switched is False
    c2 = issue_pairing_code(tmp_path)["code"]
    r2 = complete_pairing(c2, origin="https://fightcadelab.com", cloud_user_id="user_A", data_dir=tmp_path)
    assert r2["account_switched"] is False

    # 3. Pairing with different User B -> account_switched is True
    c3 = issue_pairing_code(tmp_path)["code"]
    r3 = complete_pairing(c3, origin="https://fightcadelab.com", cloud_user_id="user_B", data_dir=tmp_path)
    assert r3["account_switched"] is True
    assert r3["cloud_user_id"] == "user_B"

    # reset_sync_cursor clears last_sync_at and tombstones cleanly
    st = reset_sync_cursor(tmp_path, clear_tombstones=True)
    assert st["last_sync_at"] is None
    assert st["tombstones"] == {"moment": {}, "playlist": {}}
    assert _load_sync_state(tmp_path)["last_sync_at"] is None


def test_server_companion_pair_resets_sync_cursor_on_account_switch(tmp_path: Path) -> None:
    c1 = issue_pairing_code(tmp_path)["code"]
    complete_pairing(c1, origin="https://fightcadelab.com", cloud_user_id="user_A", data_dir=tmp_path)
    _save_sync_state(
        {"last_sync_at": "2026-11-28T12:00:00.000Z", "tombstones": {"moment": {"m1": {"deleted_at": "2026-11-28T12:00:00.000Z"}}, "playlist": {}}},
        tmp_path,
    )

    c2 = issue_pairing_code(tmp_path)["code"]
    srv = create_server(host="127.0.0.1", port=0, data_dir=tmp_path)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(
            "POST",
            "/api/companion/pair",
            body=json.dumps({"code": c2, "origin": "https://fightcadelab.com", "cloud_user_id": "user_B"}),
            headers={"Origin": "https://fightcadelab.com", "Content-Type": "application/json"},
        )
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        assert data["ok"] is True
        assert data["account_switched"] is True
        st = _load_sync_state(tmp_path)
        assert st["last_sync_at"] is None
        assert st["tombstones"] == {"moment": {}, "playlist": {}}
    finally:
        srv.shutdown()
        srv.server_close()


def test_fetch_quarks_raises_on_non_ok_res_payload() -> None:
    class _FakeResp:
        status_code = 200

        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return self._payload

    class _FakeSess:
        headers: dict[str, str] = {}

        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload

        def request(self, *args: Any, **kwargs: Any) -> _FakeResp:
            return _FakeResp(self._payload)

    with pytest.raises(RuntimeError, match="non-OK status 'err'"):
        fetch_quarks(
            username="newuser",
            max_pages=1,
            session=_FakeSess({"res": "err", "error": "user lookup failed"}),  # type: ignore[arg-type]
        )

    # OK status with empty results returns [] cleanly
    ok_res = fetch_quarks(
        username="newuser",
        max_pages=1,
        session=_FakeSess({"res": "OK", "results": {"results": []}}),  # type: ignore[arg-type]
    )
    assert ok_res == []


def test_frontend_account_switch_first_run_repair_401_and_bug_report_fallback_via_node() -> None:
    harness = r"""
const vm = require("vm");
const fs = require("fs");

const storage = new Map([["fc_mobile_user", "OldPlayer"], ["fc_companion_token", "fcl_old_tok"]]);
const elems = {
  usernameInput: { value: "OldPlayer" },
  homeFirstUser: { value: "NewPlayer" },
  matchList: { innerHTML: "" },
  btnRefresh: { disabled: false, textContent: "Refresh" },
  bugReportNoteInput: { value: "Hit a snag" },
  bugReportPreviewWrap: { classList: { _h: true, contains(c){ return c === "hidden" ? this._h : false; }, add(){ this._h = true; }, remove(){ this._h = false; } } },
  bugReportPreviewPre: { textContent: "" },
  btnBugPreviewToggle: { setAttribute(){}, textContent: "" },
  btnSendBugReport: { disabled: false, textContent: "Send Report" },
  bugReportError: { textContent: "", classList: { add(){}, remove(){} } },
  bugReportModal: { classList: { add(){}, remove(){} } },
};

const toasts = [];
const calls = [];
let pollJobsCount = 0;
let focusCount = 0;
let playlistCount = 0;
let hubNotesCount = 0;
let respCheckCount = 0;
let navTargets = [];

let fetchHandler = async (url, opts) => ({ ok: true, status: 200, json: async () => ({ ok: true }) });

const ctx = {
  window: {
    __FC_BOOTSTRAP__: { mode: "hosted_web", defaultUsername: "" },
    location: { origin: "https://fightcadelab.com", pathname: "/", search: "", hash: "" },
    history: { replaceState() {}, pushState() {}, back() {} },
    addEventListener() {},
  },
  document: {
    getElementById: (id) => elems[id] || null,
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
  fetch: (url, opts) => {
    calls.push({ url: String(url), method: (opts && opts.method) || "GET", body: opts && opts.body });
    return fetchHandler(String(url), opts || {});
  },
  URL,
  URLSearchParams,
  console,
  setTimeout,
  clearTimeout,
  toast: (m) => toasts.push(String(m)),
  syncUserControls: () => {},
  renderCharFilterControls: () => {},
  renderMatchList: () => {},
  syncModeAndStatusChrome: () => {},
  syncProCorpusGateUi: () => {},
  renderAuthControls: () => {},
  renderHomeWorkbench: () => {},
  loadHomeWorkbench: async () => {},
  loadFocusGoals: () => { focusCount += 1; },
  loadPlaylists: () => { playlistCount += 1; },
  loadHubNotes: () => { hubNotesCount += 1; },
  pollJobs: () => { pollJobsCount += 1; },
  checkForNewTakeoverResponses: () => { respCheckCount += 1; },
  navigateTo: (v) => { navTargets.push(v); },
  processMatch: async () => {},
  openMatchFromHome: () => {},
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf-8"), ctx);
vm.runInContext(fs.readFileSync(process.argv[2], "utf-8"), ctx);
vm.runInContext(fs.readFileSync(process.argv[3], "utf-8"), ctx);

// Install spies AFTER loading modules so they intercept module-defined functions cleanly
ctx.toast = (m) => toasts.push(String(m));
ctx.loadFocusGoals = () => { focusCount += 1; };
ctx.loadPlaylists = () => { playlistCount += 1; };
ctx.loadHubNotes = () => { hubNotesCount += 1; };
ctx.pollJobs = () => { pollJobsCount += 1; };
ctx.checkForNewTakeoverResponses = () => { respCheckCount += 1; };
ctx.loadHomeWorkbench = async () => {};
ctx.renderHomeWorkbench = () => {};
ctx.renderMatchList = () => {};
ctx.renderCharFilterControls = () => {};
ctx.syncUserControls = () => {};
ctx.syncModeAndStatusChrome = () => {};
ctx.syncProCorpusGateUi = () => {};
ctx.renderAuthControls = () => {};
ctx.navigateTo = (v) => { navTargets.push(v); };

(async () => {
  // 1. First-Run Process Latest: #usernameInput holds stale "OldPlayer", #homeFirstUser holds "NewPlayer", state.filter="ready"
  vm.runInContext(`
    state.auth = { authenticated: true, user: { user_id: "u_new" } };
    state.companionConnected = true;
    state.companionAccountMismatch = false;
    state.username = "OldPlayer";
    state.filter = "ready";
    state.homeData = {};
  `, ctx);
  fetchHandler = async (url, opts) => {
    if (url.includes("/api/matches/refresh")) {
      return { ok: true, status: 200, json: async () => ({ ok: true, fetched: 0, added: 0, total: 0 }) };
    }
    if (url.includes("/api/matches?")) {
      return { ok: true, status: 200, json: async () => ({ ok: true, matches: [], counts: {}, available_chars: { self: [], opp: [] } }) };
    }
    return { ok: true, status: 200, json: async () => ({ ok: true }) };
  };
  await ctx.homeFirstRunProcessLatest();
  const refreshCall1 = calls.find(c => c.url.includes("/api/matches/refresh"));
  const usernameAfterFirstRun = elems.usernameInput.value;
  const filterAfterFirstRun = vm.runInContext("state.filter", ctx);
  const zeroMatchToast = toasts[toasts.length - 1];

  // Up-to-date toast check (fetched=0, total=12)
  fetchHandler = async (url) => {
    if (url.includes("/api/matches/refresh")) {
      return { ok: true, status: 200, json: async () => ({ ok: true, fetched: 0, added: 0, total: 12 }) };
    }
    return { ok: true, status: 200, json: async () => ({ ok: true, matches: [], counts: {} }) };
  };
  await ctx.refreshFromFightcade(false, "NewPlayer");
  const upToDateToast = toasts[toasts.length - 1];

  // 2. handleBrowserPairRoute() forces full hydration (pollJobs, loadFocusGoals, loadPlaylists, loadHubNotes, checkForNewTakeoverResponses)
  pollJobsCount = 0; focusCount = 0; playlistCount = 0; hubNotesCount = 0; respCheckCount = 0;
  fetchHandler = async (url) => {
    if (url.includes("/api/auth/companion-token")) {
      return { ok: true, status: 200, json: async () => ({ ok: true, token: "fcl_cloud_new" }) };
    }
    if (url.includes("/api/companion/pair")) {
      return { ok: true, status: 200, json: async () => ({ ok: true, token: "fcl_local_new", install_id: "inst_1", cloud_user_id: "u_new" }) };
    }
    if (url.includes("/api/companion/ping")) {
      return { ok: true, status: 200, json: async () => ({ ok: true, token_valid: true, install_id: "inst_1", cloud_user_id: "u_new" }) };
    }
    if (url.includes("/api/capabilities")) {
      return { ok: true, status: 200, json: async () => ({ ok: true, mode: "local_companion", can_takeover: true, can_render: true, send_diagnostics: true }) };
    }
    return { ok: true, status: 200, json: async () => ({ ok: true }) };
  };
  await ctx.handleBrowserPairRoute("pair_code_123");
  const repairHydration = { pollJobsCount, focusCount, playlistCount, hubNotesCount, respCheckCount };

  // 3. Bug report preview + send 404 fallback when older Companion lacks /api/diagnostics/*
  calls.length = 0;
  fetchHandler = async (url) => {
    if (url.includes("/api/diagnostics/preview") || url.includes("/api/diagnostics/send")) {
      return { ok: false, status: 404, json: async () => ({ ok: false, error: "Unknown API endpoint" }) };
    }
    if (url.endsWith("/api/diagnostics")) {
      return { ok: true, status: 201, json: async () => ({ ok: true, report_id: "diag_cloud_fb_1" }) };
    }
    return { ok: true, status: 200, json: async () => ({ ok: true }) };
  };
  await ctx.toggleBugReportPreview();
  const previewFallbackText = elems.bugReportPreviewPre.textContent;
  await ctx.submitBugReport();
  const bugToast = toasts[toasts.length - 1];
  const cloudDiagCalled = calls.some(c => c.url === "/api/diagnostics" && c.method === "POST");

  // 4. companionApi() HTTP 401 -> clears token, sets companionTokenStale, unbinds cleanly
  fetchHandler = async () => ({ ok: false, status: 401, json: async () => ({ ok: false, error: "Invalid token" }) });
  let got401 = false;
  try {
    await ctx.companionApi("/api/jobs");
  } catch (e) {
    got401 = e.status === 401;
  }
  const after401 = vm.runInContext("({ connected: state.companionConnected, stale: state.companionTokenStale, tok: getCompanionToken() })", ctx);

  // 5. logoutAccount() clears username, fc_mobile_user, inputs, filter, homeData, watcher
  vm.runInContext(`
    state.username = "NewPlayer";
    state.filter = "ready";
    state.homeData = { latest_match: { quark_id: "q1" } };
    state.watcher = { phase: "idle", running: true };
  `, ctx);
  storage.set("fc_mobile_user", "NewPlayer");
  elems.usernameInput.value = "NewPlayer";
  elems.homeFirstUser.value = "NewPlayer";
  fetchHandler = async () => ({ ok: true, status: 200, json: async () => ({ ok: true }) });
  await ctx.logoutAccount();
  const afterLogout = {
    username: vm.runInContext("state.username", ctx),
    storedUser: storage.get("fc_mobile_user") || null,
    inputVal: elems.usernameInput.value,
    firstVal: elems.homeFirstUser.value,
    filter: vm.runInContext("state.filter", ctx),
    homeData: vm.runInContext("state.homeData", ctx),
    watcherKeys: Object.keys(vm.runInContext("state.watcher", ctx)),
  };

  console.log(JSON.stringify({
    refreshBody1: refreshCall1 && JSON.parse(refreshCall1.body),
    usernameAfterFirstRun,
    filterAfterFirstRun,
    zeroMatchToast,
    upToDateToast,
    repairHydration,
    previewFallbackText,
    bugToast,
    cloudDiagCalled,
    got401,
    after401,
    afterLogout,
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
            str(WEB_DIR / "js" / "home.js"),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ},
        check=False,
        timeout=15,
    )
    assert proc.returncode == 0, f"Node harness failed:\n{proc.stderr}"
    out = json.loads(proc.stdout)

    # Fix 1: First-run passes explicit username & syncs #usernameInput + resets filter
    assert out["refreshBody1"]["username"] == "NewPlayer"
    assert out["usernameAfterFirstRun"] == "NewPlayer"
    assert out["filterAfterFirstRun"] == "all"
    assert out["zeroMatchToast"] == "No 3rd Strike matches found on Fightcade for NewPlayer."
    assert out["upToDateToast"] == "Up to date (12 cached matches for NewPlayer)"

    # Fix 2: Re-pair forces full hydration including pollJobs
    assert out["repairHydration"] == {
        "pollJobsCount": 1,
        "focusCount": 1,
        "playlistCount": 1,
        "hubNotesCount": 1,
        "respCheckCount": 1,
    }

    # Fix 4: Bug report 404 fallback to cloud
    assert '"companion_diagnostics_endpoint": "unavailable"' in out["previewFallbackText"]
    assert out["cloudDiagCalled"] is True
    assert out["bugToast"] == "Bug report sent (ID: diag_cloud_fb_1)"

    # Fix 3: 401 auto-unbind + stale token + clean logout reset
    assert out["got401"] is True
    assert out["after401"] == {"connected": False, "stale": True, "tok": ""}
    assert out["afterLogout"] == {
        "username": "",
        "storedUser": None,
        "inputVal": "",
        "firstVal": "",
        "filter": "all",
        "homeData": None,
        "watcherKeys": [],
    }
