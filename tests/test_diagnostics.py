"""Tests for Option B Direct Crash & Error Diagnostics Pipeline (redaction, RVA parser, opt-out, dedup, server auth, UI)."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest

from fightcade_analysis.companion_bridge import complete_pairing, issue_pairing_code
from fightcade_analysis.diagnostics import (
    MAX_DIAG_PAYLOAD_BYTES,
    clear_diagnostics_runtime_state,
    collect_diagnostic_bundle,
    enforce_payload_size_cap,
    find_recent_fbneo_crash_log,
    is_diagnostics_enabled,
    parse_fbneo_crash_report,
    record_companion_error,
    redact_payload,
    redact_text,
    send_diagnostic_report,
)
from fightcade_analysis.env_config import save_app_config
from fightcade_analysis.server import create_server
from fightcade_analysis.takeover import TakeoverManager

WEB_DIR = Path(__file__).resolve().parents[1] / "src" / "fightcade_analysis" / "web"


@pytest.fixture(autouse=True)
def _reset_diag_state() -> None:
    clear_diagnostics_runtime_state()


def test_redaction_and_28kb_payload_truncation() -> None:
    raw = (
        r"Error in C:\Users\SecretPlayer\Documents\Fightcade\emulator\fbneo\fcadefbneo.exe "
        r"and /Users/AliceMac/Library/App and /home/boblinux/data "
        "Authorization: Bearer fcl_super_secret_token_99999 "
        "X-Fightcade-Lab-Token: tok_1234567890abcdef "
        "secret_access_key=MY_R2_SECRET_KEY_12345678 "
        "access_key_id=AKIA1234567890ABCDEF "
        "contact player.name@example.com"
    )
    cleaned = redact_text(raw)
    assert "SecretPlayer" not in cleaned
    assert r"C:\Users\<USER>\Documents" in cleaned
    assert "AliceMac" not in cleaned
    assert "/Users/<USER>/Library" in cleaned
    assert "boblinux" not in cleaned
    assert "/home/<USER>/data" in cleaned
    assert "fcl_super_secret_token_99999" not in cleaned
    assert "tok_1234567890abcdef" not in cleaned
    assert "MY_R2_SECRET_KEY_12345678" not in cleaned
    assert "AKIA1234567890ABCDEF" not in cleaned
    assert "player.name@example.com" not in cleaned
    assert "<REDACTED_EMAIL>" in cleaned

    nested = redact_payload(
        {
            "cloud_token": "fcl_abc123456789",
            "secret_access_key": "topsecret",
            "path": r"C:\Users\RealName\AppData\Local\FightcadeLab\log.txt",
        }
    )
    assert nested["cloud_token"] == "<REDACTED>"
    assert nested["secret_access_key"] == "<REDACTED>"
    assert "RealName" not in nested["path"]

    oversized = {
        "environment": {"fbneo_found": True},
        "web_events": [{"t": "00:00:01Z", "kind": "api_error", "detail": "X" * 400} for _ in range(100)],
        "companion_errors": [{"ts": "2026-11-28T00:00:00Z", "event_kind": "err", "message": "Y" * 350} for _ in range(40)],
        "takeover_last_log": [f"line {i} " + ("Z" * 200) for i in range(60)],
    }
    capped = enforce_payload_size_cap(oversized, MAX_DIAG_PAYLOAD_BYTES)
    encoded_len = len(json.dumps(capped, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    assert encoded_len <= MAX_DIAG_PAYLOAD_BYTES


def test_parse_fbneo_crash_report_extracts_exact_rva_without_paths() -> None:
    guru_log = r"""
FBNeo Guru Meditation Crash Report
Build date: Nov 28 2026 02:14:00
Exception 0xc0000005 (ACCESS_VIOLATION) at address 0x00614379
EIP = 0x00614379
Loaded module: 0x00400000 - 0x02400000 C:\Users\CleanLaptopUser\AppData\Local\FightcadeLab\bin\fcadefbneo_fast.exe
Video module: DirectX9 Alternate blitter (nVidSelect=4)
Video settings: 1920x1080 windowed 32bpp
Audio module: DirectSound3 audio output
OS build: Windows 11 Build 22631
Physical RAM: 16384 MB (9200 MB free)
Loaded path: C:\Users\CleanLaptopUser\Documents\Fightcade\ROMs\sfiii3nr1.zip
"""
    parsed = parse_fbneo_crash_report(guru_log)
    assert parsed["exception_code"] == "0xC0000005"
    assert parsed["eip"] == "0x00614379"
    assert parsed["base_address"] == "0x00400000"
    assert parsed["rva"] == "0x00214379"
    assert "DirectX9 Alternate" in parsed["video_module"]
    assert "DirectSound3" in parsed["audio_module"]
    assert "Windows 11" in parsed["os_build"]
    assert "16384 MB" in parsed["ram_summary"]
    serialized = json.dumps(parsed)
    assert "CleanLaptopUser" not in serialized
    assert "ROMs" not in serialized


def test_diagnostics_opt_out_manual_override_and_dedup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FC_DISABLE_DIAGNOSTICS", raising=False)
    assert is_diagnostics_enabled(tmp_path) is True

    calls: list[dict[str, Any]] = []

    class _FakeResp:
        status_code = 201
        content = b'{"ok":true,"report_id":"diag_test_001"}'

        def json(self) -> dict[str, Any]:
            return {"ok": True, "report_id": "diag_test_001"}

    class _FakeSess:
        def post(self, url: str, *, json: dict[str, Any], headers: dict[str, str], timeout: float) -> _FakeResp:
            calls.append({"url": url, "json": json, "headers": headers})
            return _FakeResp()

    sess = _FakeSess()

    # Auto-send #1 succeeds
    r1 = send_diagnostic_report(
        tmp_path,
        source="companion",
        event_kind="bake_error",
        extra={"error": "TimeoutError: bake timed out"},
        manual=False,
        async_send=False,
        cloud_base_url="https://fightcadelab.test",
        session=sess,
    )
    assert r1["ok"] is True
    assert r1["report_id"] == "diag_test_001"
    assert len(calls) == 1

    # Duplicate fingerprint within 15m is deduplicated
    r2 = send_diagnostic_report(
        tmp_path,
        source="companion",
        event_kind="bake_error",
        extra={"error": "TimeoutError: bake timed out"},
        manual=False,
        async_send=False,
        cloud_base_url="https://fightcadelab.test",
        session=sess,
    )
    assert r2["ok"] is False
    assert r2["skipped"] is True
    assert r2["reason"] == "dedup_window"
    assert len(calls) == 1

    # Disable automatic diagnostics via config.json -> auto send blocked
    save_app_config({"send_diagnostics": False}, data_dir=tmp_path)
    assert is_diagnostics_enabled(tmp_path) is False
    r3 = send_diagnostic_report(
        tmp_path,
        source="companion",
        event_kind="different_error",
        extra={"error": "New error"},
        manual=False,
        async_send=False,
        cloud_base_url="https://fightcadelab.test",
        session=sess,
    )
    assert r3["ok"] is False
    assert r3["skipped"] is True
    assert r3["reason"] == "diagnostics_disabled"
    assert len(calls) == 1

    # Explicit manual Send Bug Report still works even when automatic reporting is OFF
    r4 = send_diagnostic_report(
        tmp_path,
        user_note="Clicked Practice and got black screen",
        manual=True,
        async_send=False,
        cloud_base_url="https://fightcadelab.test",
        session=sess,
    )
    assert r4["ok"] is True
    assert r4["report_id"] == "diag_test_001"
    assert len(calls) == 2
    assert calls[1]["json"]["source"] == "manual"
    assert calls[1]["json"]["user_note"] == "Clicked Practice and got black screen"


def test_takeover_crash_monitor_sets_log_env_and_reports_nonzero_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    fake_exe = bin_dir / "fcadefbneo_fast.exe"
    fake_exe.write_bytes(b"MZ")
    lua_file = tmp_path / "replay_takeover.lua"
    lua_file.write_text("-- stub", encoding="utf-8")
    ss_dir = tmp_path / "savestates"
    ss_dir.mkdir(parents=True, exist_ok=True)
    (ss_dir / "1795572328477-4040_gf1200.fs").write_bytes(b"FS" * 4096)
    (ss_dir / "1795572328477-4040_gf1200.inputs").write_text("1200,0,0\n", encoding="utf-8")

    # Write a fresh crash log simulating Guru Meditation right on exit
    crash_log = bin_dir / "fcadefbneo_crash.txt"
    crash_log.write_text(
        "Exception 0xc0000005\nEIP = 0x00614379\nBase = 0x00400000\nVideo module: DX9 Alt\n",
        encoding="utf-8",
    )
    assert find_recent_fbneo_crash_log([bin_dir], time.time() - 5.0) == crash_log

    sent_reports: list[dict[str, Any]] = []
    done_evt = threading.Event()

    def _fake_send(data_dir: Path, **kw: Any) -> dict[str, Any]:
        sent_reports.append(kw)
        done_evt.set()
        return {"ok": True, "report_id": "diag_crash_1"}

    monkeypatch.setattr("fightcade_analysis.diagnostics.send_diagnostic_report", _fake_send)
    monkeypatch.setattr("fightcade_analysis.takeover.resolve_takeover_fbneo_exe", lambda _p: fake_exe)
    monkeypatch.setattr("fightcade_analysis.takeover.ensure_fbneo_config_inheritance", lambda *a, **kw: None)

    captured_env: dict[str, str] = {}

    class _CrashingProc:
        pid = 43210

        def poll(self) -> int | None:
            return None

        def wait(self, timeout: float | None = None) -> int:
            return -1073741819  # 0xC0000005

        def terminate(self) -> None:
            pass

        def kill(self) -> None:
            pass

    def _fake_popen(_cmd: str, **kw: Any) -> _CrashingProc:
        captured_env.update(kw.get("env") or {})
        return _CrashingProc()

    mgr = TakeoverManager(
        data_dir=tmp_path,
        fbneo_exe=fake_exe,
        replay_takeover_lua=lua_file,
        popen_fn=_fake_popen,
    )
    res = mgr.launch({"quark_id": "1795572328477-4040", "frame": 1200, "player": 1})
    assert res["ok"] is True
    assert captured_env["FC_TAKEOVER_LOG"].endswith(str(Path("logs") / "takeover_last.log"))
    assert done_evt.wait(timeout=3.0), "Crash monitor did not trigger diagnostic report"
    assert len(sent_reports) == 1
    rep = sent_reports[0]
    assert rep["source"] == "fbneo"
    assert rep["event_kind"] == "fbneo_crash"
    assert rep["fbneo_crash"]["rva"] == "0x00214379"
    assert rep["extra"]["returncode_hex"] == "0xC0000005"


def test_server_diagnostics_preview_send_settings_and_cross_origin_auth(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record_companion_error("test_err", RuntimeError(r"boom at C:\Users\PrivateName\file.py"))

    sent_payloads: list[dict[str, Any]] = []

    def _fake_send(data_dir: Path, **kw: Any) -> dict[str, Any]:
        sent_payloads.append(kw)
        return {"ok": True, "report_id": "diag_srv_999"}

    monkeypatch.setattr("fightcade_analysis.server.send_diagnostic_report", _fake_send)

    # Issue and complete browser pairing so cross-origin X-Fightcade-Lab-Token can be verified
    code = issue_pairing_code(tmp_path)["code"]
    paired = complete_pairing(code, origin="https://fightcadelab.com", data_dir=tmp_path)
    tok = paired["token"]

    srv = create_server(host="127.0.0.1", port=0, data_dir=tmp_path)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        # 1. Cross-origin GET /api/diagnostics/preview WITHOUT token -> 401
        c1 = HTTPConnection("127.0.0.1", port, timeout=5)
        c1.request("GET", "/api/diagnostics/preview", headers={"Origin": "https://fightcadelab.com"})
        r1 = c1.getresponse()
        r1.read()
        assert r1.status == 401

        # 2. Cross-origin GET /api/diagnostics/preview WITH valid token -> 200 & redacted
        c2 = HTTPConnection("127.0.0.1", port, timeout=5)
        c2.request(
            "GET",
            "/api/diagnostics/preview",
            headers={"Origin": "https://fightcadelab.com", "X-Fightcade-Lab-Token": tok},
        )
        r2 = c2.getresponse()
        d2 = json.loads(r2.read().decode("utf-8"))
        assert r2.status == 200
        assert d2["ok"] is True
        assert "PrivateName" not in json.dumps(d2["bundle"])
        assert "environment" in d2["bundle"]["payload"]

        # 3. Cross-origin POST /api/diagnostics/send WITHOUT token -> 401
        c3 = HTTPConnection("127.0.0.1", port, timeout=5)
        c3.request(
            "POST",
            "/api/diagnostics/send",
            body=json.dumps({"user_note": "hi"}),
            headers={"Origin": "https://fightcadelab.com", "Content-Type": "application/json"},
        )
        r3 = c3.getresponse()
        r3.read()
        assert r3.status == 401

        # 4. Cross-origin POST /api/diagnostics/send WITH valid token -> 200
        c4 = HTTPConnection("127.0.0.1", port, timeout=5)
        c4.request(
            "POST",
            "/api/diagnostics/send",
            body=json.dumps({"user_note": "Overlay broke on round 2", "web_events": [{"t": "12:00:00Z", "kind": "api_error", "detail": "/api/notes HTTP 500"}]}),
            headers={
                "Origin": "https://fightcadelab.com",
                "X-Fightcade-Lab-Token": tok,
                "Content-Type": "application/json",
            },
        )
        r4 = c4.getresponse()
        d4 = json.loads(r4.read().decode("utf-8"))
        assert r4.status == 200
        assert d4 == {"ok": True, "report_id": "diag_srv_999"}
        assert sent_payloads[0]["manual"] is True
        assert sent_payloads[0]["user_note"] == "Overlay broke on round 2"

        # 5. PATCH /api/settings send_diagnostics validation & persistence
        c5 = HTTPConnection("127.0.0.1", port, timeout=5)
        c5.request(
            "PATCH",
            "/api/settings",
            body=json.dumps({"send_diagnostics": "not_a_bool"}),
            headers={"Content-Type": "application/json"},
        )
        r5 = c5.getresponse()
        r5.read()
        assert r5.status == 400

        c6 = HTTPConnection("127.0.0.1", port, timeout=5)
        c6.request(
            "PATCH",
            "/api/settings",
            body=json.dumps({"send_diagnostics": False}),
            headers={"Content-Type": "application/json"},
        )
        r6 = c6.getresponse()
        d6 = json.loads(r6.read().decode("utf-8"))
        assert r6.status == 200
        assert d6["send_diagnostics"] is False

        c7 = HTTPConnection("127.0.0.1", port, timeout=5)
        c7.request("GET", "/api/capabilities")
        r7 = c7.getresponse()
        d7 = json.loads(r7.read().decode("utf-8"))
        assert r7.status == 200
        assert d7["send_diagnostics"] is False
    finally:
        srv.shutdown()
        srv.server_close()


def test_frontend_diagnostics_ui_copy_redaction_and_zero_em_dashes() -> None:
    index_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert 'id="bugReportModal"' in index_html
    assert 'id="bugReportPreviewPre"' in index_html
    # Extract the bugReportModal section and verify zero em dashes & zero Cloudflare/R2 jargon
    bug_idx = index_html.index('id="bugReportModal"')
    bug_chunk = index_html[bug_idx : bug_idx + 1800]
    assert "—" not in bug_chunk
    assert "Cloudflare" not in bug_chunk
    assert "(R2)" not in bug_chunk

    harness = r"""
const vm = require("vm");
const fs = require("fs");

const storage = new Map();
const ctx = {
  window: { __FC_BOOTSTRAP__: { mode: "local_companion", defaultUsername: "jaguar" }, location: { origin: "http://127.0.0.1:8765", pathname: "/", search: "", hash: "" }, addEventListener() {} },
  document: { getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], addEventListener: () => {} },
  localStorage: {
    getItem: (k) => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: (k) => storage.delete(k),
  },
  navigator: { userAgent: "Mozilla/5.0 Test" },
  URL,
  console,
  setTimeout,
  clearTimeout,
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf-8"), ctx);
vm.runInContext(fs.readFileSync(process.argv[2], "utf-8"), ctx);

const redacted = ctx.redactWebDiagText("C:\\Users\\Alice\\file.txt Bearer fcl_secret12345678 test@example.com ?token=abc");
ctx.recordDiagEvent("api_error", "/api/notes HTTP 500 for C:\\Users\\Bob\\x");
const snap = ctx.getDiagEventsSnapshot();

vm.runInContext(`
  state.capabilities = {
    mode: "local_companion",
    can_takeover: true,
    can_render: true,
    send_diagnostics: true,
    has_cloud_token: true,
    byoc: { connected: false, used_bytes: 0, cap_gb: 9 },
    disk_cache: { total_gb: 0.4, cap_gb: 5.0, match_count: 1, protected_count: 0 },
    environment: { fbneo_found: true, rom_found: true, ffmpeg_found: true, fast_fbneo_found: true }
  };
  _popDiagnosticsOpen = true;
`, ctx);
const localPop = ctx.buildStatusPopoverHtml();

vm.runInContext(`
  state.capabilities = { mode: "hosted_web", companion_paired: false, can_takeover: false };
  _popDiagnosticsOpen = true;
`, ctx);
const hostedPop = ctx.buildStatusPopoverHtml();

console.log(JSON.stringify({ redacted, snap, localPop, hostedPop, enabledDefault: ctx.isWebDiagnosticsEnabled() }));
"""
    proc = subprocess.run(
        ["node", "-e", harness, str(WEB_DIR / "js" / "state.js"), str(WEB_DIR / "js" / "status_popover.js")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ},
        check=False,
        timeout=15,
    )
    assert proc.returncode == 0, f"Node harness failed:\n{proc.stderr}"
    out = json.loads(proc.stdout)
    assert "Alice" not in out["redacted"]
    assert "fcl_secret12345678" not in out["redacted"]
    assert "test@example.com" not in out["redacted"]
    assert "token=abc" not in out["redacted"]
    assert len(out["snap"]) == 1
    assert "Bob" not in out["snap"][0]["detail"]
    assert out["enabledDefault"] is True

    for html_snip in (out["localPop"], out["hostedPop"]):
        assert "Automatic error reports" in html_snip
        assert "Send Bug Report" in html_snip
        assert "—" not in html_snip
        assert "Cloudflare" not in html_snip
        assert "(R2)" not in html_snip
