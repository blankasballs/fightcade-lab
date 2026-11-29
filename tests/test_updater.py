from __future__ import annotations

import ctypes
import hashlib
import json
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import pytest

from fightcade_analysis import companion_bridge, diagnostics, fetch_replays, server, updater, version

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "src" / "fightcade_analysis" / "web"


class _FakeResp:
    def __init__(
        self,
        *,
        status_code: int = 200,
        json_data: dict | None = None,
        text: str = "",
        body: bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self._json_data = json_data
        self.text = text
        self._body = body
        self.headers = dict(headers or {})
        if body and "Content-Length" not in self.headers:
            self.headers["Content-Length"] = str(len(body))

    def json(self):
        return self._json_data

    def iter_content(self, chunk_size: int = 65536):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i : i + chunk_size]


class _FakeSession:
    def __init__(self, routes: dict[str, _FakeResp]) -> None:
        self.routes = routes
        self.requested_urls: list[str] = []

    def get(self, url: str, **_kwargs):
        self.requested_urls.append(url)
        if url in self.routes:
            return self.routes[url]
        return _FakeResp(status_code=404, text="not found")


def _http_json(
    url: str,
    *,
    method: str = "GET",
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = dict(headers or {})
    if body is not None and "Content-Type" not in req_headers:
        req_headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return int(resp.status), json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        return int(err.code), json.loads(raw) if raw else {}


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


def test_companion_version_single_source_of_truth() -> None:
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.MULTILINE)
    assert m is not None
    assert version.COMPANION_VERSION == m.group(1)
    assert diagnostics.get_app_version() == version.COMPANION_VERSION
    assert fetch_replays.COMPANION_VERSION == version.COMPANION_VERSION
    assert version.parse_semver(version.COMPANION_VERSION) >= (0, 1, 7)


def test_parse_semver_and_is_version_older_edge_cases() -> None:
    assert version.parse_semver("0.1.7") == (0, 1, 7)
    assert version.parse_semver("v1.2.10") == (1, 2, 10)
    assert version.parse_semver("  V0.0.0  ") == (0, 0, 0)

    assert version.is_version_older("0.1.2", "0.1.5") is True
    assert version.is_version_older("0.1.9", "0.1.10") is True
    assert version.is_version_older("0.1.7", "0.1.7") is False
    assert version.is_version_older("0.1.8", "0.1.7") is False
    assert version.is_version_older("0.2.0", "0.1.99") is False

    for bad in ("", "0.1", "0.1.7-beta1", "0.1.7+build", "01.1.7", "1.2.3.4", "latest", None):
        with pytest.raises(ValueError):
            version.parse_semver(bad)


def test_validate_installer_url_strict_allowlist() -> None:
    good = "https://github.com/blankasballs/fightcade-lab/releases/download/v0.1.8/FightcadeLabSetup-0.1.8.exe"
    assert updater.validate_installer_url(good, "0.1.8") == good
    assert updater.validate_installer_url(f"  {good}  ", "v0.1.8") == good

    bad_urls = [
        "http://github.com/blankasballs/fightcade-lab/releases/download/v0.1.8/FightcadeLabSetup-0.1.8.exe",
        "https://evil.example.com/blankasballs/fightcade-lab/releases/download/v0.1.8/FightcadeLabSetup-0.1.8.exe",
        "https://github.com/blankasballs/fightcade-lab/releases/download/v0.1.7/FightcadeLabSetup-0.1.7.exe",
        "https://github.com/blankasballs/fightcade-lab/releases/download/v0.1.8/../v0.1.7/FightcadeLabSetup-0.1.8.exe",
        good + "?token=evil",
        "https://github.com/otheruser/fightcade-lab/releases/download/v0.1.8/FightcadeLabSetup-0.1.8.exe",
        "",
    ]
    for bad in bad_urls:
        with pytest.raises(ValueError):
            updater.validate_installer_url(bad, "0.1.8")


def test_sha256_cross_check_and_download_verification(tmp_path: Path) -> None:
    payload = b"MZ" + b"\x90" * 4096
    good_sha = hashlib.sha256(payload).hexdigest()
    wrong_sha = "0" * 64
    ver = "9.9.9"
    dl_url = f"https://github.com/blankasballs/fightcade-lab/releases/download/v{ver}/FightcadeLabSetup-{ver}.exe"
    sums_url = f"https://github.com/blankasballs/fightcade-lab/releases/download/v{ver}/SHA256SUMS.txt"

    # 1. Empty pinned hash -> parses SHA256SUMS.txt cleanly
    sess_ok = _FakeSession({
        sums_url: _FakeResp(text=f"{good_sha}  FightcadeLabSetup-{ver}.exe\n"),
        dl_url: _FakeResp(body=payload),
    })
    assert updater.fetch_expected_sha256(ver, "", session=sess_ok) == good_sha

    # 2. Both pinned and SHA256SUMS.txt present & matching -> ok
    assert updater.fetch_expected_sha256(ver, good_sha, session=sess_ok) == good_sha

    # 3. Pinned and SHA256SUMS.txt mismatch -> MUST raise!
    sess_mismatch = _FakeSession({
        sums_url: _FakeResp(text=f"{wrong_sha}  FightcadeLabSetup-{ver}.exe\n"),
    })
    with pytest.raises(ValueError, match="mismatch"):
        updater.fetch_expected_sha256(ver, good_sha, session=sess_mismatch)

    # 4. Valid download verifies hash and atomically renames .part -> .exe
    seen_pct: list[int] = []
    out_exe = updater.download_and_verify_installer(
        ver,
        dl_url,
        good_sha,
        download_dir=tmp_path / "updates",
        session=sess_ok,
        progress_cb=seen_pct.append,
        min_bytes=1024,
    )
    assert out_exe.is_file()
    assert out_exe.read_bytes() == payload
    assert not (tmp_path / "updates" / f"FightcadeLabSetup-{ver}.exe.part").exists()
    assert seen_pct[-1] == 100

    # 5. Corrupted payload raises ValueError and deletes .part file
    sess_corrupt = _FakeSession({dl_url: _FakeResp(body=payload + b"TAMPERED")})
    corrupt_dir = tmp_path / "updates_corrupt"
    with pytest.raises(ValueError, match="SHA-256 verification failed"):
        updater.download_and_verify_installer(
            ver,
            dl_url,
            good_sha,
            download_dir=corrupt_dir,
            session=sess_corrupt,
            min_bytes=1024,
        )
    assert not (corrupt_dir / f"FightcadeLabSetup-{ver}.exe.part").exists()
    assert not (corrupt_dir / f"FightcadeLabSetup-{ver}.exe").exists()


def test_http_update_endpoints_security_and_downgrade_protection(tmp_path: Path) -> None:
    updater.reset_update_state_for_tests()
    issued = companion_bridge.issue_pairing_code(tmp_path)
    paired = companion_bridge.complete_pairing(issued["code"], origin="https://fightcadelab.com", data_dir=tmp_path)
    tok = paired["token"]

    restart_called = threading.Event()
    srv = server.create_server(
        host="127.0.0.1",
        port=0,
        data_dir=tmp_path,
        watch_matches=False,
        on_update_restart=restart_called.set,
    )
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    try:
        # 1. Ping exposes canonical version and boolean uri_scheme_registered
        st, ping = _http_json(f"{base}/api/companion/ping")
        assert st == 200
        assert ping["version"] == version.COMPANION_VERSION
        assert ping["companion_version"] == version.COMPANION_VERSION
        assert isinstance(ping["uri_scheme_registered"], bool)

        # 2. Cross-origin POST /api/companion/update requires trusted origin + token
        st_unauth, _ = _http_json(
            f"{base}/api/companion/update",
            method="POST",
            body={"confirm": True},
            headers={"Origin": "https://fightcadelab.com"},
        )
        assert st_unauth == 401

        st_evil, _ = _http_json(
            f"{base}/api/companion/update",
            method="POST",
            body={"confirm": True},
            headers={"Origin": "https://evil.example.com", "X-Fightcade-Lab-Token": tok},
        )
        assert st_evil == 403

        # 3. Missing confirm: true rejected with 400
        st_noc, err_noc = _http_json(
            f"{base}/api/companion/update",
            method="POST",
            body={"confirm": False, "url": "https://evil.example.com/pwn.exe"},
            headers={"Origin": "https://fightcadelab.com", "X-Fightcade-Lab-Token": tok},
        )
        assert st_noc == 400
        assert "confirm" in err_noc["error"].lower()

        # 4. Downgrade / same-version blocked even if caller injects higher version/url in body
        fake_same_cfg = _FakeSession({
            "https://fightcadelab.com/companion/config.json": _FakeResp(
                json_data={
                    "min_companion_version": "0.1.5",
                    "latest_companion_version": version.COMPANION_VERSION,
                    "latest_installer_url": f"https://github.com/blankasballs/fightcade-lab/releases/download/v{version.COMPANION_VERSION}/FightcadeLabSetup-{version.COMPANION_VERSION}.exe",
                }
            )
        })
        with patch.object(updater.requests, "get", side_effect=fake_same_cfg.get):
            st_same, body_same = _http_json(
                f"{base}/api/companion/update",
                method="POST",
                body={
                    "confirm": True,
                    "version": "9.9.9",
                    "url": "https://evil.example.com/pwn.exe",
                    "sha256": "a" * 64,
                },
                headers={"Origin": "https://fightcadelab.com", "X-Fightcade-Lab-Token": tok},
            )
        assert st_same == 400
        assert body_same["code"] == "already_up_to_date"
        # Caller-injected evil URL was NEVER requested!
        assert all("evil.example.com" not in u for u in fake_same_cfg.requested_urls)

        # 5. GET /api/companion/update-status requires token cross-origin and succeeds with token
        st_ust_no, _ = _http_json(
            f"{base}/api/companion/update-status",
            headers={"Origin": "https://fightcadelab.com"},
        )
        assert st_ust_no == 401

        st_ust_ok, ust = _http_json(
            f"{base}/api/companion/update-status",
            headers={"Origin": "https://fightcadelab.com", "X-Fightcade-Lab-Token": tok},
        )
        assert st_ust_ok == 200
        assert ust["ok"] is True
        assert ust["current_version"] == version.COMPANION_VERSION

        # 6. Synchronous verified upgrade triggers launcher + on_update_restart callback
        updater.reset_update_state_for_tests()
        payload = b"MZ" + b"\x41" * 2048
        good_sha = hashlib.sha256(payload).hexdigest()
        next_ver = "9.9.9"
        dl_url = f"https://github.com/blankasballs/fightcade-lab/releases/download/v{next_ver}/FightcadeLabSetup-{next_ver}.exe"
        sums_url = f"https://github.com/blankasballs/fightcade-lab/releases/download/v{next_ver}/SHA256SUMS.txt"
        sess_up = _FakeSession({
            "https://fightcadelab.com/companion/config.json": _FakeResp(
                json_data={
                    "min_companion_version": "0.1.5",
                    "latest_companion_version": next_ver,
                    "latest_installer_url": dl_url,
                    "latest_installer_sha256": good_sha,
                }
            ),
            sums_url: _FakeResp(text=f"{good_sha}  FightcadeLabSetup-{next_ver}.exe\n"),
            dl_url: _FakeResp(body=payload),
        })
        launched_paths: list[Path] = []
        res_up = updater.start_companion_update(
            tmp_path,
            on_restart_requested=restart_called.set,
            allow_non_frozen=True,
            session=sess_up,
            async_run=False,
            launcher_fn=lambda p: (launched_paths.append(p), 43210)[1],
            min_bytes=1024,
            restart_delay_s=0.05,
        )
        assert res_up["ok"] is True
        assert res_up["launched"] is True
        assert res_up["pid"] == 43210
        assert len(launched_paths) == 1 and launched_paths[0].is_file()
        assert restart_called.wait(timeout=2.0)
    finally:
        srv.shutdown()
        srv.server_close()
        updater.reset_update_state_for_tests()


def test_tray_menu_shows_update_available_item() -> None:
    from fightcade_analysis import tray_app

    if sys.platform != "win32":
        pytest.skip("Win32 HMENU test requires Windows")
    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32
    kernel32 = ctypes.windll.kernel32
    tray_app._configure_win32_tray_signatures(user32, shell32, kernel32)
    hmenu = tray_app.build_tray_popup_menu(
        user32,
        watcher_paused=False,
        startup_enabled=False,
        uri_registered=True,
        update_available_version="0.1.8",
    )
    try:
        buf = ctypes.create_unicode_buffer(128)
        n = user32.GetMenuStringW(hmenu, tray_app.CMD_UPDATE_COMPANION, buf, 128, tray_app.MF_BYCOMMAND)
        assert n > 0
        assert buf.value == "Update Available (v0.1.8)"
    finally:
        user32.DestroyMenu(hmenu)


def test_frontend_version_alignment_prompts_and_404_fallback() -> None:
    state_js = (WEB_DIR / "js" / "state.js").as_posix()
    pop_js = (WEB_DIR / "js" / "status_popover.js").as_posix()
    home_js = (WEB_DIR / "js" / "home.js").as_posix()
    matches_js = (WEB_DIR / "js" / "matches.js").as_posix()

    script = f"""
const fs = require("fs");
const vm = require("vm");

let _openedUrls = [];
let _toasts = [];
const _els = Object.create(null);
function makeEl(id) {{
  if (!_els[id]) {{
    _els[id] = {{
      id,
      innerHTML: "",
      textContent: "",
      value: "",
      style: {{}},
      dataset: {{}},
      setAttribute() {{}},
      removeAttribute() {{}},
      getAttribute() {{ return null; }},
      classList: {{
        _s: new Set(),
        add(...cs) {{ cs.forEach(c => this._s.add(c)); }},
        remove(...cs) {{ cs.forEach(c => this._s.delete(c)); }},
        toggle(c, f) {{ if (f === undefined) {{ if (this._s.has(c)) this._s.delete(c); else this._s.add(c); }} else if (f) this._s.add(c); else this._s.delete(c); }},
        contains(c) {{ return this._s.has(c); }},
      }},
      getBoundingClientRect: () => ({{ bottom: 48, right: 1200, width: 120, height: 32 }}),
    }};
  }}
  return _els[id];
}}

const _store = Object.create(null);
const sandbox = {{
  console,
  window: {{
    innerWidth: 1280,
    innerHeight: 800,
    __FC_BOOTSTRAP__: {{
      mode: "hosted_web",
      minCompanionVersion: "0.1.5",
      latestCompanionVersion: "0.1.7",
      latestInstallerUrl: "https://github.com/blankasballs/fightcade-lab/releases/download/v0.1.7/FightcadeLabSetup-0.1.7.exe",
    }},
    location: {{ origin: "https://fightcadelab.com", pathname: "/", search: "", hash: "" }},
    history: {{ pushState() {{}}, replaceState() {{}}, back() {{}} }},
    open(url) {{ _openedUrls.push(String(url)); }},
    addEventListener() {{}},
    scrollTo() {{}},
    matchMedia: () => ({{ matches: false }}),
  }},
  history: {{ pushState() {{}}, replaceState() {{}}, back() {{}} }},
  navigator: {{ userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64)" }},
  document: {{
    title: "",
    hidden: false,
    documentElement: {{ clientWidth: 1280, clientHeight: 800, getAttribute: () => "dark", setAttribute() {{}}, classList: {{ toggle() {{}} }} }},
    body: {{ classList: {{ toggle() {{}} }} }},
    getElementById: (id) => makeEl(id),
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener() {{}},
  }},
  HTMLVideoElement: {{ prototype: {{}} }},
  localStorage: {{
    getItem(k) {{ return k in _store ? _store[k] : null; }},
    setItem(k, v) {{ _store[k] = String(v); }},
    removeItem(k) {{ delete _store[k]; }},
  }},
  URLSearchParams, Date, Intl, Math, Set, Map, JSON, Array, Object, String, Number, Boolean, RegExp, Promise,
  encodeURIComponent, decodeURIComponent,
  setInterval: () => 1, clearInterval() {{}}, setTimeout: () => 1, clearTimeout() {{}},
  requestAnimationFrame: (fn) => fn(),
}};
sandbox.window.document = sandbox.document;
vm.createContext(sandbox);
for (const p of [{json.dumps(state_js)}, {json.dumps(pop_js)}, {json.dumps(home_js)}, {json.dumps(matches_js)}]) {{
  vm.runInContext(fs.readFileSync(p, "utf8"), sandbox, {{ filename: p }});
}}
sandbox.toast = (msg) => {{ _toasts.push(String(msg)); }};
sandbox.api = async () => ({{ ok: true, matches: [], notes: [], playlists: [], focus_goals: {{ active: [] }} }});

(async () => {{
  const out = await vm.runInContext(`(async () => {{
    state.auth = {{ authenticated: true, user: {{ user_id: "u1", discord_username: "AkumaMain" }}, has_byoc: false, has_companion: true }};
    state.homeData = {{ authenticated: true, latest_match: null, recent_matches: [], focus_goals: {{ active: [] }}, playlists: [], pulse: {{ notes_total: 0 }} }};
    setCompanionToken("tok_valid");

    // Case 1: Outdated Companion (v0.1.2 < min 0.1.5) -> unbinds & renders Update Windows Companion CTA
    companionApi = async (path) => {{
      if (path === "/api/companion/ping") {{
        return {{ ok: true, version: "0.1.2", token_valid: true, cloud_user_id: "u1", uri_scheme_registered: true }};
      }}
      throw new Error("Should not call capabilities on outdated Companion!");
    }};
    const boundOutdated = await probeLocalCompanion();
    const outdatedPopHtml = buildStatusPopoverHtml();
    renderHomeWorkbench();
    const outdatedHomeHtml = document.getElementById("homeContent").innerHTML;
    renderHostedByocFunnel(true);
    const outdatedMatchesHtml = document.getElementById("matchList").innerHTML;

    // Case 2: Compatible but older than latest (v0.1.5 < 0.1.7) -> binds cleanly & shows Update Now banner
    companionApi = async (path, opts) => {{
      if (path === "/api/companion/ping") {{
        return {{ ok: true, version: "0.1.5", token_valid: true, cloud_user_id: "u1", uri_scheme_registered: true }};
      }}
      if (path === "/api/capabilities") {{
        return {{ ok: true, mode: "local_companion", can_takeover: true, can_render: true, has_cloud_token: true, byoc: {{ connected: false }}, disk_cache: {{ total_gb: 0, cap_gb: 5 }}, environment: {{ fbneo_found: true, rom_found: true }} }};
      }}
      if (path === "/api/companion/update") {{
        const err = new Error("Unknown API endpoint");
        err.status = 404;
        throw err;
      }}
      return {{ ok: true }};
    }};
    const boundCompat = await probeLocalCompanion();
    const compatPopHtml = buildStatusPopoverHtml();

    // Case 3: Update Now on pre-updater Companion (404) -> opens installer download & calm toast
    const updRes = await triggerCompanionUpdateNow();

    // Case 4: Unregistered URI scheme -> shows tray fallback hint on Connect Companion
    setCompanionToken("");
    companionApi = async (path) => {{
      if (path === "/api/companion/ping") {{
        return {{ ok: true, version: "0.1.7", token_valid: false, cloud_user_id: "u1", uri_scheme_registered: false }};
      }}
      return {{ ok: true }};
    }};
    await probeLocalCompanion();
    const unregPopHtml = buildStatusPopoverHtml();
    renderHomeWorkbench();
    const unregHomeHtml = document.getElementById("homeContent").innerHTML;

    return {{
      boundOutdated,
      outdatedFlag: state.companionOutdated,
      outdatedPopHtml,
      outdatedHomeHtml,
      outdatedMatchesHtml,
      boundCompat,
      compatPopHtml,
      updRes,
      unregPopHtml,
      unregHomeHtml,
    }};
  }})()`, sandbox);
  console.log(JSON.stringify({{ ...out, openedUrls: _openedUrls, toasts: _toasts }}));
}})();
"""
    res = _run_node(script)

    assert res["boundOutdated"] is False
    assert "Update Windows Companion (v0.1.2 -&gt; v0.1.7) →" in res["outdatedPopHtml"]
    assert "Update Windows Companion (v0.1.2 -&gt; v0.1.7) →" in res["outdatedHomeHtml"]
    assert "Update Windows Companion (v0.1.2 -&gt; v0.1.7) →" in res["outdatedMatchesHtml"]

    assert res["boundCompat"] is True
    assert "Update available (v0.1.7)" in res["compatPopHtml"]
    assert "Update Now" in res["compatPopHtml"]
    assert "Download manually →" in res["compatPopHtml"]

    assert res["updRes"]["fallback_manual"] is True
    assert any("FightcadeLabSetup-0.1.7.exe" in u for u in res["openedUrls"])
    assert any("manual update" in t.lower() for t in res["toasts"])

    assert "right-click the Fightcade Lab tray icon and choose Pair Browser" in res["unregPopHtml"]
    assert "right-click the Fightcade Lab tray icon and choose Pair Browser" in res["unregHomeHtml"]

    for html_blob in (
        res["outdatedPopHtml"],
        res["outdatedHomeHtml"],
        res["outdatedMatchesHtml"],
        res["compatPopHtml"],
        res["unregPopHtml"],
        res["unregHomeHtml"],
    ):
        assert "—" not in html_blob and "&mdash;" not in html_blob.lower()
        assert "cloudflare" not in html_blob.lower()
        assert "(r2)" not in html_blob.lower()
