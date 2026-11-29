"""SHA-256-verified, single-flight in-app Companion updater.

Security invariants:
  - Never runs automatically without explicit user action (`confirm=True` or tray click).
  - Never accepts caller-supplied URLs, versions, paths, or hashes.
  - Fetches release metadata strictly from the trusted cloud base (`/companion/config.json`).
  - Enforces strict semver upgrade (`target > current`, zero downgrades).
  - Enforces exact HTTPS GitHub Releases URL matching the target semver.
  - Refuses to launch unless streamed download matches a verified 64-hex SHA-256 hash
    (cross-checking `latest_installer_sha256` against `SHA256SUMS.txt` whenever both exist).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from typing import Any, Callable

import requests

from fightcade_analysis.companion_bridge import get_cloud_base_url
from fightcade_analysis.env_config import DEFAULT_DATA_DIR, is_frozen_runtime
from fightcade_analysis.fetch_replays import DEFAULT_UA
from fightcade_analysis.version import COMPANION_VERSION, is_version_older, parse_semver

logger = logging.getLogger("fightcade_lab.updater")

ALLOWED_RELEASE_PREFIX = "https://github.com/blankasballs/fightcade-lab/releases/download/"
DEFAULT_RELEASES_URL = "https://github.com/blankasballs/fightcade-lab/releases"
MIN_INSTALLER_BYTES = 1_000_000
MAX_INSTALLER_BYTES = 300_000_000

_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$", re.IGNORECASE)
_ACTIVE_STATUSES = frozenset({"checking", "downloading", "verifying", "installing"})


class UpdateError(RuntimeError):
    """Base error for Companion update checks/downloads."""

    def __init__(self, message: str, *, status_code: int = 400, code: str = "update_error") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class UpdateInProgressError(UpdateError):
    def __init__(self, message: str = "A Companion update is already in progress.") -> None:
        super().__init__(message, status_code=409, code="update_in_progress")


_UPDATE_LOCK = threading.Lock()
_UPDATE_STATE: dict[str, Any] = {
    "status": "idle",  # idle | checking | downloading | verifying | installing | ready_manual | error
    "progress_pct": 0,
    "current_version": COMPANION_VERSION,
    "target_version": None,
    "latest_version": None,
    "min_version": None,
    "update_available": False,
    "update_required": False,
    "installer_url": None,
    "installer_sha256": None,
    "installer_path": None,
    "releases_url": DEFAULT_RELEASES_URL,
    "is_frozen": False,
    "error": None,
    "checked_at": None,
}


def reset_update_state_for_tests() -> None:
    """Reset module-level updater state cleanly between unit tests."""
    with _UPDATE_LOCK:
        _UPDATE_STATE.clear()
        _UPDATE_STATE.update(
            {
                "status": "idle",
                "progress_pct": 0,
                "current_version": COMPANION_VERSION,
                "target_version": None,
                "latest_version": None,
                "min_version": None,
                "update_available": False,
                "update_required": False,
                "installer_url": None,
                "installer_sha256": None,
                "installer_path": None,
                "releases_url": DEFAULT_RELEASES_URL,
                "is_frozen": is_frozen_runtime(),
                "error": None,
                "checked_at": None,
            }
        )


def _canonical_version(raw: object) -> str:
    maj, minor, patch = parse_semver(raw)
    return f"{maj}.{minor}.{patch}"


def validate_installer_url(url: str, expected_version: str) -> str:
    """Strictly require exact GitHub Releases HTTPS URL for `expected_version`."""
    ver = _canonical_version(expected_version)
    expected = f"{ALLOWED_RELEASE_PREFIX}v{ver}/FightcadeLabSetup-{ver}.exe"
    clean = str(url or "").strip()
    if clean != expected:
        raise ValueError(f"Installer URL does not match strict GitHub Releases target for v{ver}")
    return clean


def _parse_sha256sums(text: str, filename: str) -> str | None:
    pat = re.compile(rf"^\s*([0-9a-fA-F]{{64}})\s+\*?{re.escape(filename)}\s*$")
    for line in str(text or "").splitlines():
        m = pat.match(line)
        if m:
            return m.group(1).lower()
    return None


def fetch_expected_sha256(
    expected_version: str,
    pinned_sha256: str = "",
    *,
    session: Any | None = None,
    timeout: float = 15.0,
) -> str:
    """Resolve and cross-check the 64-hex SHA-256 for `FightcadeLabSetup-<ver>.exe`.

    - Validates `pinned_sha256` if provided.
    - Fetches `SHA256SUMS.txt` from the exact GitHub Release tag.
    - If both `pinned_sha256` and `SHA256SUMS.txt` are present, strictly requires equality.
    - Raises `ValueError` if no valid 64-hex hash can be verified.
    """
    ver = _canonical_version(expected_version)
    pinned = str(pinned_sha256 or "").strip().lower()
    if pinned and not _SHA256_HEX_RE.match(pinned):
        raise ValueError("Pinned installer SHA-256 must be a valid 64-character hex string")

    filename = f"FightcadeLabSetup-{ver}.exe"
    sums_url = f"{ALLOWED_RELEASE_PREFIX}v{ver}/SHA256SUMS.txt"
    http = session if session is not None else requests

    sums_hash: str | None = None
    fetch_err: str | None = None
    try:
        resp = http.get(sums_url, headers={"User-Agent": DEFAULT_UA}, timeout=timeout)
        status_code = int(getattr(resp, "status_code", 0) or 0)
        if status_code == 200:
            sums_hash = _parse_sha256sums(getattr(resp, "text", ""), filename)
            if not sums_hash and not pinned:
                fetch_err = f"SHA256SUMS.txt did not contain an entry for {filename}"
        else:
            fetch_err = f"SHA256SUMS.txt returned HTTP {status_code}"
    except Exception as exc:  # noqa: BLE001
        fetch_err = str(exc)

    if pinned and sums_hash:
        if not hmac.compare_digest(pinned, sums_hash):
            raise ValueError("Installer SHA-256 mismatch between cloud manifest and SHA256SUMS.txt")
        return pinned
    if sums_hash:
        return sums_hash
    if pinned:
        return pinned
    raise ValueError(f"Could not verify installer SHA-256 for v{ver}: {fetch_err or 'missing hash'}")


def download_and_verify_installer(
    target_version: str,
    installer_url: str,
    expected_sha256: str,
    *,
    download_dir: Path,
    session: Any | None = None,
    progress_cb: Callable[[int], None] | None = None,
    min_bytes: int = MIN_INSTALLER_BYTES,
    max_bytes: int = MAX_INSTALLER_BYTES,
    timeout: float = 120.0,
) -> Path:
    """Stream-download installer into `.part`, verify SHA-256, and atomically rename."""
    ver = _canonical_version(target_version)
    safe_url = validate_installer_url(installer_url, ver)
    expected = str(expected_sha256 or "").strip().lower()
    if not _SHA256_HEX_RE.match(expected):
        raise ValueError("expected_sha256 must be a valid 64-character hex string")

    out_dir = download_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    final_path = out_dir / f"FightcadeLabSetup-{ver}.exe"
    part_path = out_dir / f"FightcadeLabSetup-{ver}.exe.part"

    http = session if session is not None else requests
    hasher = hashlib.sha256()
    total_written = 0
    try:
        resp = http.get(safe_url, headers={"User-Agent": DEFAULT_UA}, stream=True, timeout=timeout)
        status_code = int(getattr(resp, "status_code", 0) or 0)
        if status_code != 200:
            raise UpdateError(f"Installer download failed (HTTP {status_code})", status_code=502, code="download_failed")

        raw_clen = (getattr(resp, "headers", None) or {}).get("Content-Length")
        expected_len = int(raw_clen) if raw_clen and str(raw_clen).isdigit() else 0
        if expected_len > max_bytes:
            raise ValueError(f"Installer exceeds maximum allowed size ({expected_len} > {max_bytes})")

        with part_path.open("wb") as fh:
            for chunk in resp.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                total_written += len(chunk)
                if total_written > max_bytes:
                    raise ValueError(f"Installer download exceeded maximum allowed size ({max_bytes} bytes)")
                fh.write(chunk)
                hasher.update(chunk)
                if progress_cb is not None and expected_len > 0:
                    pct = min(99, int((total_written * 100) // expected_len))
                    try:
                        progress_cb(pct)
                    except Exception:  # noqa: BLE001
                        pass

        if total_written < min_bytes:
            raise ValueError(f"Downloaded installer is unexpectedly small ({total_written} bytes)")

        actual_hex = hasher.hexdigest().lower()
        if not hmac.compare_digest(actual_hex, expected):
            raise ValueError(f"SHA-256 verification failed for FightcadeLabSetup-{ver}.exe")

        os.replace(str(part_path), str(final_path))
        if progress_cb is not None:
            try:
                progress_cb(100)
            except Exception:  # noqa: BLE001
                pass
        return final_path
    except Exception:
        try:
            part_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def launch_silent_in_place_installer(installer_path: Path) -> int:
    """Spawn the verified Inno Setup installer detached for silent in-place upgrade."""
    exe_path = installer_path.resolve()
    if not exe_path.is_file():
        raise FileNotFoundError(f"Verified installer not found: {exe_path}")
    cmd = [
        str(exe_path),
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/CLOSEAPPLICATIONS",
    ]
    creationflags = 0
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        close_fds=True,
        creationflags=creationflags,
    )
    return int(proc.pid)


def check_for_companion_update(
    data_dir: Path = DEFAULT_DATA_DIR,
    *,
    session: Any | None = None,
    cloud_base_url: str | None = None,
    timeout: float = 6.0,
) -> dict[str, Any]:
    """Fetch `/companion/config.json` from trusted cloud base and compare semver."""
    base = str(cloud_base_url or get_cloud_base_url()).rstrip("/")
    cfg_url = f"{base}/companion/config.json"
    http = session if session is not None else requests
    frozen = is_frozen_runtime()

    try:
        resp = http.get(cfg_url, headers={"User-Agent": DEFAULT_UA}, timeout=timeout)
        status_code = int(getattr(resp, "status_code", 0) or 0)
        if status_code != 200:
            raise RuntimeError(f"HTTP {status_code}")
        doc = resp.json()
        if not isinstance(doc, dict):
            raise RuntimeError("Invalid JSON payload")
    except Exception as exc:  # noqa: BLE001
        logger.debug("Update check skipped (%s): %s", cfg_url, exc)
        return {
            "ok": False,
            "current_version": COMPANION_VERSION,
            "latest_version": None,
            "min_version": None,
            "update_available": False,
            "update_required": False,
            "installer_url": None,
            "installer_sha256": "",
            "releases_url": DEFAULT_RELEASES_URL,
            "is_frozen": frozen,
            "error": str(exc),
        }

    raw_latest = str(doc.get("latest_companion_version") or "").strip()
    raw_min = str(doc.get("min_companion_version") or "").strip()
    releases_url = str(doc.get("releases_url") or DEFAULT_RELEASES_URL).strip() or DEFAULT_RELEASES_URL

    latest_ver: str | None = None
    min_ver: str | None = None
    try:
        if raw_latest:
            latest_ver = _canonical_version(raw_latest)
    except ValueError:
        latest_ver = None
    try:
        if raw_min:
            min_ver = _canonical_version(raw_min)
    except ValueError:
        min_ver = None

    update_available = bool(latest_ver and is_version_older(COMPANION_VERSION, latest_ver))
    update_required = bool(min_ver and is_version_older(COMPANION_VERSION, min_ver))

    raw_url = str(doc.get("latest_installer_url") or "").strip()
    valid_url: str | None = None
    if latest_ver and raw_url:
        try:
            valid_url = validate_installer_url(raw_url, latest_ver)
        except ValueError:
            valid_url = None
    elif latest_ver:
        valid_url = f"{ALLOWED_RELEASE_PREFIX}v{latest_ver}/FightcadeLabSetup-{latest_ver}.exe"

    raw_sha = str(doc.get("latest_installer_sha256") or "").strip().lower()
    valid_sha = raw_sha if _SHA256_HEX_RE.match(raw_sha) else ""

    result = {
        "ok": True,
        "current_version": COMPANION_VERSION,
        "latest_version": latest_ver,
        "min_version": min_ver,
        "update_available": update_available,
        "update_required": update_required,
        "installer_url": valid_url,
        "installer_sha256": valid_sha,
        "releases_url": releases_url,
        "is_frozen": frozen,
    }

    with _UPDATE_LOCK:
        _UPDATE_STATE["current_version"] = COMPANION_VERSION
        _UPDATE_STATE["latest_version"] = latest_ver
        _UPDATE_STATE["min_version"] = min_ver
        _UPDATE_STATE["update_available"] = update_available
        _UPDATE_STATE["update_required"] = update_required
        _UPDATE_STATE["installer_url"] = valid_url
        _UPDATE_STATE["installer_sha256"] = valid_sha
        _UPDATE_STATE["releases_url"] = releases_url
        _UPDATE_STATE["is_frozen"] = frozen
        _UPDATE_STATE["checked_at"] = time.time()

    return result


def get_update_status(
    data_dir: Path = DEFAULT_DATA_DIR,
    *,
    refresh_if_stale: bool = False,
    session: Any | None = None,
    cloud_base_url: str | None = None,
) -> dict[str, Any]:
    """Return a snapshot of the current Companion update state."""
    should_refresh = False
    with _UPDATE_LOCK:
        st = dict(_UPDATE_STATE)
        checked_at = st.get("checked_at")
        if refresh_if_stale and st.get("status") not in _ACTIVE_STATUSES:
            if not checked_at or (time.time() - float(checked_at)) > 300.0:
                should_refresh = True

    if should_refresh:
        check_for_companion_update(data_dir, session=session, cloud_base_url=cloud_base_url)
        with _UPDATE_LOCK:
            st = dict(_UPDATE_STATE)

    return {
        "ok": True,
        "status": st.get("status") or "idle",
        "progress_pct": int(st.get("progress_pct") or 0),
        "current_version": COMPANION_VERSION,
        "target_version": st.get("target_version"),
        "latest_version": st.get("latest_version"),
        "min_version": st.get("min_version"),
        "update_available": bool(st.get("update_available", False)),
        "update_required": bool(st.get("update_required", False)),
        "installer_path": st.get("installer_path"),
        "releases_url": st.get("releases_url") or DEFAULT_RELEASES_URL,
        "is_frozen": is_frozen_runtime(),
        "error": st.get("error"),
    }


def start_companion_update(
    data_dir: Path = DEFAULT_DATA_DIR,
    *,
    on_restart_requested: Callable[[], None] | None = None,
    allow_non_frozen: bool = False,
    session: Any | None = None,
    cloud_base_url: str | None = None,
    async_run: bool = True,
    launcher_fn: Callable[[Path], int] | None = None,
    min_bytes: int = MIN_INSTALLER_BYTES,
    restart_delay_s: float = 0.5,
) -> dict[str, Any]:
    """Verify release metadata, download & SHA-256 verify installer, and launch silent upgrade."""
    with _UPDATE_LOCK:
        if _UPDATE_STATE.get("status") in _ACTIVE_STATUSES:
            raise UpdateInProgressError()
        _UPDATE_STATE["status"] = "checking"
        _UPDATE_STATE["progress_pct"] = 0
        _UPDATE_STATE["error"] = None
        _UPDATE_STATE["installer_path"] = None

    try:
        info = check_for_companion_update(data_dir, session=session, cloud_base_url=cloud_base_url)
        if not info.get("ok"):
            raise UpdateError(
                f"Could not check latest Companion release: {info.get('error') or 'network error'}",
                status_code=502,
                code="check_failed",
            )
        target_ver = info.get("latest_version")
        if not target_ver or not is_version_older(COMPANION_VERSION, target_ver):
            raise UpdateError(
                f"Companion v{COMPANION_VERSION} is already up to date.",
                status_code=400,
                code="already_up_to_date",
            )
        installer_url = validate_installer_url(str(info.get("installer_url") or ""), target_ver)
        pinned_sha = str(info.get("installer_sha256") or "")
    except Exception as exc:
        with _UPDATE_LOCK:
            _UPDATE_STATE["status"] = "error"
            _UPDATE_STATE["error"] = str(exc)
        raise

    with _UPDATE_LOCK:
        _UPDATE_STATE["target_version"] = target_ver
        _UPDATE_STATE["status"] = "verifying"

    result_box: dict[str, Any] = {}
    err_box: list[BaseException] = []

    def _worker() -> None:
        try:
            expected_sha = fetch_expected_sha256(target_ver, pinned_sha, session=session)
            with _UPDATE_LOCK:
                _UPDATE_STATE["status"] = "downloading"
                _UPDATE_STATE["progress_pct"] = 0

            def _on_progress(pct: int) -> None:
                with _UPDATE_LOCK:
                    _UPDATE_STATE["progress_pct"] = max(0, min(100, int(pct)))

            updates_dir = data_dir.resolve() / "updates"
            installer_path = download_and_verify_installer(
                target_ver,
                installer_url,
                expected_sha,
                download_dir=updates_dir,
                session=session,
                progress_cb=_on_progress,
                min_bytes=min_bytes,
            )

            frozen = is_frozen_runtime()
            if not frozen and not allow_non_frozen:
                with _UPDATE_LOCK:
                    _UPDATE_STATE["status"] = "ready_manual"
                    _UPDATE_STATE["progress_pct"] = 100
                    _UPDATE_STATE["installer_path"] = str(installer_path)
                result_box.update(
                    {
                        "ok": True,
                        "launched": False,
                        "reason": "source_runtime",
                        "target_version": target_ver,
                        "installer_path": str(installer_path),
                    }
                )
                return

            with _UPDATE_LOCK:
                _UPDATE_STATE["status"] = "installing"
                _UPDATE_STATE["progress_pct"] = 100
                _UPDATE_STATE["installer_path"] = str(installer_path)

            spawn = launcher_fn or launch_silent_in_place_installer
            pid = spawn(installer_path)
            logger.info("Launched silent Companion installer v%s (pid=%s)", target_ver, pid)
            result_box.update(
                {
                    "ok": True,
                    "launched": True,
                    "pid": pid,
                    "target_version": target_ver,
                    "installer_path": str(installer_path),
                }
            )
            if on_restart_requested is not None:
                t = threading.Timer(max(0.05, float(restart_delay_s)), on_restart_requested)
                t.daemon = True
                t.start()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Companion update to v%s failed: %s", target_ver, exc)
            with _UPDATE_LOCK:
                _UPDATE_STATE["status"] = "error"
                _UPDATE_STATE["error"] = str(exc)
            err_box.append(exc)

    if async_run:
        worker_thread = threading.Thread(target=_worker, name="fc-companion-updater", daemon=True)
        worker_thread.start()
        return {
            "ok": True,
            "started": True,
            "status": "verifying",
            "current_version": COMPANION_VERSION,
            "target_version": target_ver,
            "is_frozen": is_frozen_runtime(),
            "releases_url": info.get("releases_url") or DEFAULT_RELEASES_URL,
        }

    _worker()
    if err_box:
        raise err_box[0]
    return result_box
