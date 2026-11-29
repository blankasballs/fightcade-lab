"""Windows System Tray Companion wrapper (pure stdlib `ctypes` Win32 `Shell_NotifyIconW`).

Zero-terminal desktop experience for non-technical Fightcade players:
  - Runs the local HTTP Companion (`127.0.0.1:8765`) + `LiveMatchWatcher` + `ProcessingQueue`
    quietly in background threads without opening a console window.
  - Exposes a clean Windows tray icon & context menu:
      * Open Fightcade Lab
      * Pause / Resume Auto-Capture
      * Activity Log (`data/logs/companion.log`)
      * Start with Windows (`HKCU\\...\\Run\\FightcadeLab`, zero UAC)
      * Register `fightcadelab://` Takeover Links
      * Quit
  - Handles `--uri "fightcadelab://..."` CLI invocations cleanly.
  - Fetches remote stewardship config (`/companion/config.json`) on startup.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
import threading
import webbrowser
from typing import Any

from fightcade_analysis.cloud_sync import cancel_pending_metadata_sync
from fightcade_analysis.companion_bridge import (
    fetch_remote_companion_config,
    get_cloud_base_url,
    get_pairing_state,
    issue_pairing_code,
    revoke_pairing,
)
from fightcade_analysis.env_config import DEFAULT_DATA_DIR, is_frozen_runtime
from fightcade_analysis.mobile_ui import WEB_ASSETS_DIR
from fightcade_analysis.server import DEFAULT_HOST, DEFAULT_PORT, create_server
from fightcade_analysis.updater import (
    DEFAULT_RELEASES_URL,
    check_for_companion_update,
    start_companion_update,
)
from fightcade_analysis.uri_scheme import (
    dispatch_companion_uri,
    is_uri_scheme_registered,
    register_uri_scheme,
)

STARTUP_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_REG_VALUE = "FightcadeLabCompanion"


def companion_log_path(data_dir: Path = DEFAULT_DATA_DIR) -> Path:
    return data_dir.resolve() / "logs" / "companion.log"


def configure_companion_logging(data_dir: Path = DEFAULT_DATA_DIR) -> Path:
    """Attach a rolling UTF-8 file logger (`1 MB x 3`) under `data/logs/companion.log`."""
    log_path = companion_log_path(data_dir)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("fightcade_lab")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(str(log_path), maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(handler)
    return log_path


def build_startup_command() -> str:
    if is_frozen_runtime():
        return f'"{Path(sys.executable).resolve()}"'
    py_exe = Path(sys.executable).resolve()
    pyw = py_exe.with_name("pythonw.exe")
    runner = pyw if pyw.is_file() else py_exe
    return f'"{runner}" -m fightcade_analysis.tray_app'


def is_start_with_windows_enabled() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_PATH) as key:
            val, _ = winreg.QueryValueEx(key, STARTUP_REG_VALUE)
            return bool(str(val or "").strip())
    except OSError:
        return False


def set_start_with_windows(enabled: bool, command: str | None = None) -> dict[str, Any]:
    """Toggle `HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run\\FightcadeLabCompanion`."""
    if sys.platform != "win32":
        return {"ok": False, "enabled": False, "error": "Windows startup toggle requires win32"}
    import winreg

    if enabled:
        cmd = command or build_startup_command()
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_PATH) as key:
            winreg.SetValueEx(key, STARTUP_REG_VALUE, 0, winreg.REG_SZ, cmd)
        return {"ok": True, "enabled": True, "command": cmd}

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, STARTUP_REG_VALUE)
    except OSError:
        pass
    return {"ok": True, "enabled": False}


# ---------------------------------------------------------------------------
# Pure-Win32 Tray Icon Controller (`Shell_NotifyIconW`)
# ---------------------------------------------------------------------------

WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_COMMAND = 0x0111
WM_USER = 0x0400
WM_TRAYICON = WM_USER + 20
WM_TRAY_QUIT = WM_USER + 21
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

MF_STRING = 0x00000000
MF_CHECKED = 0x00000008
MF_SEPARATOR = 0x00000800
TPM_LEFTALIGN = 0x0000
TPM_BOTTOMALIGN = 0x0020
IDI_APPLICATION = 32512
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040


def _load_tray_icon(user32: Any, icon_path: Path | None = None) -> tuple[Any, bool]:
    """Load `favicon.ico` via Win32 `LoadImageW`, falling back cleanly to `IDI_APPLICATION`."""
    ico = icon_path or (WEB_ASSETS_DIR / "favicon.ico")
    try:
        if ico.is_file():
            user32.LoadImageW.argtypes = [
                wintypes.HINSTANCE,
                wintypes.LPCWSTR,
                wintypes.UINT,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.UINT,
            ]
            user32.LoadImageW.restype = wintypes.HANDLE
            hicon = user32.LoadImageW(None, str(ico), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
            if hicon:
                return hicon, True
    except Exception:  # noqa: BLE001
        pass
    user32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR]
    user32.LoadIconW.restype = wintypes.HICON
    return user32.LoadIconW(None, ctypes.cast(IDI_APPLICATION, wintypes.LPCWSTR)), False

CMD_OPEN = 1001
CMD_TOGGLE_WATCHER = 1002
CMD_ACTIVITY_LOG = 1003
CMD_TOGGLE_STARTUP = 1004
CMD_REGISTER_URI = 1005
CMD_PAIR_BROWSER = 1006
CMD_UPDATE_COMPANION = 1007
CMD_UNPAIR_ACCOUNT = 1008
CMD_QUIT = 1099

MF_BYCOMMAND = 0x00000000


def _configure_win32_tray_signatures(user32: Any, shell32: Any, kernel32: Any) -> None:
    """Declare explicit 64-bit-safe argtypes/restype on all Win32 tray APIs (prevents HMENU/HWND truncation)."""
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE

    user32.RegisterClassW.argtypes = [ctypes.c_void_p]
    user32.RegisterClassW.restype = wintypes.ATOM

    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        wintypes.HMENU,
        wintypes.HINSTANCE,
        wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND

    user32.CreatePopupMenu.argtypes = []
    user32.CreatePopupMenu.restype = wintypes.HMENU

    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.AppendMenuW.restype = wintypes.BOOL

    user32.GetMenuStringW.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.LPWSTR, ctypes.c_int, wintypes.UINT]
    user32.GetMenuStringW.restype = ctypes.c_int

    user32.TrackPopupMenu.argtypes = [
        wintypes.HMENU,
        wintypes.UINT,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        ctypes.c_void_p,
    ]
    user32.TrackPopupMenu.restype = wintypes.BOOL

    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.DestroyMenu.restype = wintypes.BOOL

    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL

    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL

    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL

    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t

    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL

    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = ctypes.c_int

    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL

    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = ctypes.c_ssize_t

    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.PostQuitMessage.restype = None

    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.c_void_p]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL


def format_tray_tooltip(*, paired: bool, watcher_paused: bool) -> str:
    """Build dynamic Windows tray hover tooltip (zero em dashes)."""
    if not paired:
        return "Fightcade Lab Companion · Unpaired"
    if watcher_paused:
        return "Fightcade Lab Companion · Paused"
    return "Fightcade Lab Companion · Watching"


def build_tray_popup_menu(
    user32: Any,
    *,
    watcher_paused: bool,
    startup_enabled: bool,
    uri_registered: bool,
    update_available_version: str | None = None,
    paired: bool = False,
) -> Any:
    """Create and populate the Win32 tray context menu with 64-bit-safe Unicode labels."""
    hmenu = user32.CreatePopupMenu()
    if update_available_version:
        user32.AppendMenuW(hmenu, MF_STRING, CMD_UPDATE_COMPANION, f"Update Available (v{update_available_version})")
        user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
    user32.AppendMenuW(hmenu, MF_STRING, CMD_OPEN, "Open Fightcade Lab")
    user32.AppendMenuW(hmenu, MF_STRING, CMD_PAIR_BROWSER, "Pair Browser")
    if paired:
        user32.AppendMenuW(hmenu, MF_STRING, CMD_UNPAIR_ACCOUNT, "Disconnect / Unpair Account")
    pause_label = "Resume Auto-Capture" if watcher_paused else "Pause Auto-Capture"
    user32.AppendMenuW(hmenu, MF_STRING, CMD_TOGGLE_WATCHER, pause_label)
    user32.AppendMenuW(hmenu, MF_STRING, CMD_ACTIVITY_LOG, "Activity Log")
    user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
    startup_flags = MF_STRING | (MF_CHECKED if startup_enabled else 0)
    user32.AppendMenuW(hmenu, startup_flags, CMD_TOGGLE_STARTUP, "Start with Windows")
    uri_flags = MF_STRING | (MF_CHECKED if uri_registered else 0)
    user32.AppendMenuW(hmenu, uri_flags, CMD_REGISTER_URI, "Register fightcadelab:// Links")
    user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
    user32.AppendMenuW(hmenu, MF_STRING, CMD_QUIT, "Quit Fightcade Lab")
    return hmenu


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
    ]


class CompanionTrayController:
    """High-level controller bridging tray actions, local HTTP server & `LiveMatchWatcher`."""

    def __init__(
        self,
        *,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        data_dir: Path = DEFAULT_DATA_DIR,
        watch_matches: bool = True,
        open_browser_on_start: bool = False,
    ) -> None:
        self.host = host
        self.port = port
        self.data_dir = data_dir.resolve()
        self.watch_matches = watch_matches
        self.open_browser_on_start = open_browser_on_start
        self.log_path = configure_companion_logging(self.data_dir)
        self.logger = logging.getLogger("fightcade_lab")
        self.server: Any | None = None
        self._server_thread: threading.Thread | None = None
        self._remote_cfg: dict[str, Any] = {}
        self._update_available_version: str | None = None
        self._update_releases_url: str = DEFAULT_RELEASES_URL
        self._update_check_timer: threading.Timer | None = None
        self._tray_hwnd: int = 0
        self._tray_user32: Any | None = None
        self._tray_shell32: Any | None = None
        self._tray_nid: Any | None = None

    def update_tray_tooltip(self) -> str:
        """Refresh the live Win32 tray tooltip to reflect Watching / Paused / Unpaired state."""
        pairing = get_pairing_state(self.data_dir)
        tip = format_tray_tooltip(
            paired=bool(pairing.get("paired")),
            watcher_paused=self.is_watcher_paused(),
        )
        if self._tray_nid is not None and self._tray_shell32 is not None:
            try:
                self._tray_nid.szTip = tip[:127]
                self._tray_nid.uFlags = NIF_TIP
                self._tray_shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self._tray_nid))
            except Exception:  # noqa: BLE001
                pass
        return tip

    def disconnect_account(self) -> dict[str, Any]:
        """Unpair local Companion and best-effort revoke its Cloud token."""
        cancel_pending_metadata_sync(self.data_dir)
        res = revoke_pairing(self.data_dir)
        self.logger.info("Disconnected/unpaired account via tray menu")
        self.update_tray_tooltip()
        return res

    @property
    def url(self) -> str:
        display_host = "127.0.0.1" if self.host in ("0.0.0.0", "::", "") else self.host
        return f"http://{display_host}:{self.port}/"

    def request_graceful_exit(self) -> None:
        """Cleanly stop the Companion backend and exit the Win32 tray loop (used for in-place updates)."""
        self.logger.info("Graceful Companion exit requested for update.")
        self.stop_backend()
        if self._tray_hwnd and self._tray_user32 is not None:
            try:
                self._tray_user32.PostMessageW(self._tray_hwnd, WM_TRAY_QUIT, 0, 0)
            except Exception:  # noqa: BLE001
                pass

    def _run_background_update_check(self) -> None:
        try:
            info = check_for_companion_update(self.data_dir)
            if info.get("ok") and info.get("update_available") and info.get("latest_version"):
                self._update_available_version = str(info["latest_version"])
                self._update_releases_url = str(info.get("releases_url") or DEFAULT_RELEASES_URL)
                self.logger.info("Companion update available: v%s", self._update_available_version)
        except Exception as exc:  # noqa: BLE001
            self.logger.debug("Background update check failed: %s", exc)

    def start_backend(self) -> None:
        self.logger.info("Starting Fightcade Lab Companion on %s (data=%s)", self.url, self.data_dir)
        self._remote_cfg = fetch_remote_companion_config(self.data_dir)
        self.logger.info(
            "Remote stewardship config loaded (source=%s, api_enabled=%s, max_backfill_hr=%s)",
            self._remote_cfg.get("source"),
            self._remote_cfg.get("fightcade_api_enabled"),
            self._remote_cfg.get("max_backfill_per_hour"),
        )
        self.server = create_server(
            host=self.host,
            port=self.port,
            data_dir=self.data_dir,
            auto_refresh_index=False,
            watch_matches=self.watch_matches,
            on_update_restart=self.request_graceful_exit,
        )
        self._server_thread = threading.Thread(
            target=self.server.serve_forever,
            name="fc-companion-http",
            daemon=True,
        )
        self._server_thread.start()
        if self._update_check_timer is not None:
            self._update_check_timer.cancel()
        self._update_check_timer = threading.Timer(15.0, self._run_background_update_check)
        self._update_check_timer.daemon = True
        self._update_check_timer.start()
        if self.open_browser_on_start:
            self.open_web_ui()

    def stop_backend(self) -> None:
        if self._update_check_timer is not None:
            self._update_check_timer.cancel()
            self._update_check_timer = None
        if self.server is not None:
            self.logger.info("Stopping Fightcade Lab Companion...")
            try:
                self.server.shutdown()
                self.server.server_close()
            except Exception as exc:  # noqa: BLE001
                self.logger.warning("Error shutting down server: %s", exc)
            self.server = None

    def is_watcher_paused(self) -> bool:
        watcher = getattr(self.server, "fc_watcher", None) if self.server is not None else None
        if watcher is None:
            return True
        return bool(watcher.is_paused())

    def toggle_watcher_pause(self) -> bool:
        watcher = getattr(self.server, "fc_watcher", None) if self.server is not None else None
        if watcher is None:
            return True
        new_paused = not watcher.is_paused()
        watcher.set_paused(new_paused)
        self.logger.info("Auto-capture %s via tray menu", "paused" if new_paused else "resumed")
        self.update_tray_tooltip()
        return new_paused

    def open_pair_browser(self) -> str:
        """Mint a fresh single-use pairing code and open https://fightcadelab.com/pair?code=<code>."""
        issued = issue_pairing_code(self.data_dir)
        target = str(issued.get("pair_url") or f"{get_cloud_base_url().rstrip('/')}/")
        webbrowser.open(target)
        return target

    def open_web_ui(self) -> str:
        """Open https://fightcadelab.com/ (or /pair?code=<code> on first unpaired launch)."""
        pairing = get_pairing_state(self.data_dir)
        if not pairing.get("paired"):
            return self.open_pair_browser()
        target = f"{get_cloud_base_url().rstrip('/')}/"
        webbrowser.open(target)
        return target

    def open_activity_log(self) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.log_path.exists():
            self.log_path.write_text("Fightcade Lab Companion log initialized.\n", encoding="utf-8")
        if sys.platform == "win32":
            os.startfile(str(self.log_path))  # type: ignore[attr-defined]
        else:
            webbrowser.open(self.log_path.as_uri())

    def trigger_tray_update(self) -> None:
        """Run verified 1-click self-updater when frozen, or open GitHub Releases when running from source."""
        if not is_frozen_runtime():
            webbrowser.open(self._update_releases_url or DEFAULT_RELEASES_URL)
            return
        try:
            start_companion_update(self.data_dir, on_restart_requested=self.request_graceful_exit)
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("Tray update launch failed (%s); opening releases page", exc)
            webbrowser.open(self._update_releases_url or DEFAULT_RELEASES_URL)

    def handle_menu_command(self, cmd_id: int) -> bool:
        """Execute a tray menu command. Returns False when Quit was requested."""
        if cmd_id == CMD_UPDATE_COMPANION:
            self.trigger_tray_update()
        elif cmd_id == CMD_OPEN:
            self.open_web_ui()
        elif cmd_id == CMD_PAIR_BROWSER:
            self.open_pair_browser()
        elif cmd_id == CMD_UNPAIR_ACCOUNT:
            self.disconnect_account()
        elif cmd_id == CMD_TOGGLE_WATCHER:
            self.toggle_watcher_pause()
        elif cmd_id == CMD_ACTIVITY_LOG:
            self.open_activity_log()
        elif cmd_id == CMD_TOGGLE_STARTUP:
            set_start_with_windows(not is_start_with_windows_enabled())
        elif cmd_id == CMD_REGISTER_URI:
            register_uri_scheme()
        elif cmd_id == CMD_QUIT:
            return False
        return True

    def run_tray_loop(self) -> int:
        """Run the native Win32 message loop with tray icon until Quit."""
        if sys.platform != "win32":
            self.start_backend()
            try:
                while self._server_thread and self._server_thread.is_alive():
                    self._server_thread.join(timeout=0.5)
            except KeyboardInterrupt:
                pass
            finally:
                self.stop_backend()
            return 0

        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        kernel32 = ctypes.windll.kernel32
        _configure_win32_tray_signatures(user32, shell32, kernel32)

        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HICON),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
            ]

        self.start_backend()
        hwnd_ref: list[int] = [0]

        def _show_menu(hwnd: int) -> None:
            pairing = get_pairing_state(self.data_dir)
            self.update_tray_tooltip()
            hmenu = build_tray_popup_menu(
                user32,
                watcher_paused=self.is_watcher_paused(),
                startup_enabled=is_start_with_windows_enabled(),
                uri_registered=is_uri_scheme_registered(),
                update_available_version=self._update_available_version,
                paired=bool(pairing.get("paired")),
            )
            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(hwnd)
            user32.TrackPopupMenu(hmenu, TPM_LEFTALIGN | TPM_BOTTOMALIGN, pt.x, pt.y, 0, hwnd, None)
            user32.PostMessageW(hwnd, WM_NULL, 0, 0)
            user32.DestroyMenu(hmenu)

        def _wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_TRAYICON:
                if lparam in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    self.open_web_ui()
                elif lparam == WM_RBUTTONUP:
                    _show_menu(hwnd)
                return 0
            if msg == WM_TRAY_QUIT:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_COMMAND:
                cmd_id = wparam & 0xFFFF
                if not self.handle_menu_command(cmd_id):
                    user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wnd_proc_cb = WNDPROC(_wnd_proc)
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = f"FightcadeLabTray_{os.getpid()}"
        wc = WNDCLASSW()
        wc.lpfnWndProc = wnd_proc_cb
        wc.hInstance = hinst
        wc.lpszClassName = cls_name
        user32.RegisterClassW(ctypes.byref(wc))

        hwnd = user32.CreateWindowExW(0, cls_name, "Fightcade Lab Companion", 0, 0, 0, 0, 0, None, None, hinst, None)
        hwnd_ref[0] = hwnd
        self._tray_hwnd = hwnd
        self._tray_user32 = user32

        hicon, owns_icon = _load_tray_icon(user32)
        nid = _NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = hicon
        init_pairing = get_pairing_state(self.data_dir)
        nid.szTip = format_tray_tooltip(
            paired=bool(init_pairing.get("paired")),
            watcher_paused=self.is_watcher_paused(),
        )[:127]
        self._tray_shell32 = shell32
        self._tray_nid = nid
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))

        msg_struct = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg_struct), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg_struct))
                user32.DispatchMessageW(ctypes.byref(msg_struct))
        finally:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
            if owns_icon and hicon:
                try:
                    user32.DestroyIcon.argtypes = [wintypes.HICON]
                    user32.DestroyIcon(hicon)
                except Exception:  # noqa: BLE001
                    pass
            self.stop_backend()
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fightcade Lab Windows System Tray Companion.")
    parser.add_argument("--host", default=DEFAULT_HOST, help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Bind port (default: 8765)")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--no-watch-matches", action="store_true")
    parser.add_argument("--open", action="store_true", help="Open Fightcade Lab in default browser on startup")
    parser.add_argument("--uri", default=None, help="Dispatch a fightcadelab:// URI and exit")
    args = parser.parse_args(argv)

    if args.uri:
        try:
            res = dispatch_companion_uri(
                args.uri,
                companion_base=f"http://127.0.0.1:{args.port}",
                data_dir=args.data_dir,
            )
            print(res)
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"[tray] URI dispatch failed: {exc}", file=sys.stderr)
            return 1

    ctrl = CompanionTrayController(
        host=args.host,
        port=args.port,
        data_dir=args.data_dir,
        watch_matches=not args.no_watch_matches,
        open_browser_on_start=args.open,
    )
    return ctrl.run_tray_loop()


if __name__ == "__main__":
    raise SystemExit(main())
