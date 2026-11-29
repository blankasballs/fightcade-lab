"""Direct Crash & Error Diagnostics Pipeline (Option B: Error-Only ON by Default + 1-Click OFF).

Provides strict client-side PII/secret redaction, in-memory Companion error ring buffer,
FBNeo Guru Meditation crash-log parsing (RVA + blitter metadata only, zero user paths),
28 KB payload capping, per-session auto-report deduplication/throttling, and upload to
`<cloud_base_url>/api/diagnostics`.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import re
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from fightcade_analysis.companion_bridge import get_cloud_base_url, get_cloud_token
from fightcade_analysis.env_config import (
    DEFAULT_DATA_DIR,
    inspect_environment,
    is_frozen_runtime,
    load_app_config,
)

MAX_DIAG_PAYLOAD_BYTES = 28 * 1024  # Safely below the 32 KB server limit
MAX_ERROR_RING_SIZE = 30
AUTO_DEDUP_WINDOW_SECONDS = 15 * 60  # 15 min per fingerprint
AUTO_MAX_PER_HOUR = 10
DIAG_USER_AGENT = "FightcadeLab-Companion/0.1 (+https://fightcadelab.com)"

_RING_LOCK = threading.Lock()
_ERROR_RING: deque[dict[str, Any]] = deque(maxlen=MAX_ERROR_RING_SIZE)
_DEDUP_LOCK = threading.Lock()
_LAST_SENT_BY_FP: dict[str, float] = {}
_AUTO_SENT_TIMESTAMPS: deque[float] = deque()

# Redaction patterns (belt-and-suspenders client-side scrubbing)
_WIN_USER_RE = re.compile(r"([A-Za-z]:[/\\]+Users[/\\]+)[^/\\\s\"'`<>|]+", re.IGNORECASE)
_POSIX_USER_RE = re.compile(r"(/(?:Users|home)/)[^/\s\"'`<>|]+")
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]{6,}", re.IGNORECASE)
_LAB_TOKEN_HDR_RE = re.compile(r"(X-Fightcade-Lab-Token[\"' \t:=]+)[A-Za-z0-9._~+/=-]{6,}", re.IGNORECASE)
_FCL_TOKEN_RE = re.compile(r"\b(?:fcl|fc)_[A-Za-z0-9_-]{8,}\b")
_NAMED_SECRET_RE = re.compile(
    r"((?:secret_access_key|access_key_id|read_secret_access_key|read_access_key_id|"
    r"cloud_token|pairing_token|session_secret|api_key|authorization|set-cookie|cookie)"
    r"[\"' \t:=]+)[^\s\"',;&}\]]+",
    re.IGNORECASE,
)
_GENERIC_SECRET_RE = re.compile(
    r"(\b(?:secret|token|password|passwd|private_key)\b\s*[:=]\s*[\"']?)[A-Za-z0-9+/_=-]{16,}",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

_SENSITIVE_KEY_PARTS = (
    "secret",
    "password",
    "passwd",
    "cookie",
    "authorization",
    "cloud_token",
    "pairing_token",
    "access_key_id",
)

# FBNeo Guru Meditation crash log parsers (metadata only — never paths or handles)
_EXC_CODE_RE = re.compile(
    r"(?:Exception(?:\s+code)?\s*[:=]?\s*|code\s*[:=]\s*)(0x[0-9a-fA-F]{6,8})",
    re.IGNORECASE,
)
_EIP_RE = re.compile(
    r"(?:\bEIP\s*[:=]\s*|at\s+address\s+|at\s+)(0x[0-9a-fA-F]{6,8})",
    re.IGNORECASE,
)
_BASE_ADDR_RE = re.compile(
    r"(?:(?:fcadefbneo(?:_fast)?(?:\.exe)?[^\r\n]*?\b(?:base|at)\s*[:=]?\s*)|"
    r"(?:\bbase(?:_address|\s+address)?\s*[:=]\s*))(0x[0-9a-fA-F]{6,8})",
    re.IGNORECASE,
)
_MODULE_RANGE_RE = re.compile(
    r"(0x[0-9a-fA-F]{6,8})\s*[-–]\s*0x[0-9a-fA-F]{6,8}[^\r\n]*?fcadefbneo",
    re.IGNORECASE,
)
_BUILD_DATE_RE = re.compile(r"(?:Build\s+date|Compiled(?:\s+on)?)\s*[:=]\s*([^\r\n]{3,80})", re.IGNORECASE)
_VIDEO_MOD_RE = re.compile(r"(?:Video\s+(?:module|blitter|driver)|Blitter)\s*[:=]\s*([^\r\n]{2,80})", re.IGNORECASE)
_VIDEO_SET_RE = re.compile(r"(?:Video\s+settings|Display\s+mode)\s*[:=]\s*([^\r\n]{2,100})", re.IGNORECASE)
_AUDIO_MOD_RE = re.compile(r"(?:Audio\s+(?:module|driver)|Sound\s+driver)\s*[:=]\s*([^\r\n]{2,80})", re.IGNORECASE)
_OS_BUILD_RE = re.compile(r"(?:OS(?:\s+version|\s+build)?|Windows)\s*[:=]\s*([^\r\n]{2,100})", re.IGNORECASE)
_RAM_SUMMARY_RE = re.compile(r"(?:Physical\s+RAM|Memory|RAM)\s*[:=]\s*([^\r\n]{2,100})", re.IGNORECASE)


def clear_diagnostics_runtime_state() -> None:
    """Clear in-memory ring buffer and deduplication caches (primarily for unit tests)."""
    with _RING_LOCK:
        _ERROR_RING.clear()
    with _DEDUP_LOCK:
        _LAST_SENT_BY_FP.clear()
        _AUTO_SENT_TIMESTAMPS.clear()


def get_app_version() -> str:
    """Return installed package version or fallback from pyproject.toml."""
    try:
        v = importlib.metadata.version("fightcade-analysis")
        if v:
            return str(v)
    except Exception:  # noqa: BLE001
        pass
    try:
        pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
        if pyproject.is_file():
            m = re.search(r'^version\s*=\s*"([^"]+)"', pyproject.read_text(encoding="utf-8"), re.MULTILINE)
            if m:
                return m.group(1).strip()
    except Exception:  # noqa: BLE001
        pass
    return "0.1.0"


def get_os_info() -> str:
    """Return compact redacted OS string."""
    try:
        return redact_text(f"{platform.system()} {platform.release()} ({platform.machine()})")[:160]
    except Exception:  # noqa: BLE001
        return "unknown"


def is_diagnostics_enabled(data_dir: Path = DEFAULT_DATA_DIR) -> bool:
    """Return True unless `send_diagnostics` is explicitly set to False in `data/config.json`."""
    cfg = load_app_config(data_dir)
    if "send_diagnostics" not in cfg:
        return True
    raw = cfg.get("send_diagnostics")
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return bool(raw)
    if isinstance(raw, str):
        return raw.strip().lower() not in ("0", "false", "no", "off")
    return True


def redact_text(text: str) -> str:
    """Scrub user profile names, auth tokens, S3/R2 secrets, cookies, and emails from text."""
    s = str(text or "")
    s = _WIN_USER_RE.sub(r"\1<USER>", s)
    s = _POSIX_USER_RE.sub(r"\1<USER>", s)
    s = _BEARER_RE.sub(r"\1<REDACTED>", s)
    s = _LAB_TOKEN_HDR_RE.sub(r"\1<REDACTED>", s)
    s = _FCL_TOKEN_RE.sub("<REDACTED_TOKEN>", s)
    s = _NAMED_SECRET_RE.sub(r"\1<REDACTED>", s)
    s = _GENERIC_SECRET_RE.sub(r"\1<REDACTED>", s)
    s = _EMAIL_RE.sub("<REDACTED_EMAIL>", s)
    return s


def redact_payload(obj: Any, _depth: int = 0) -> Any:
    """Recursively redact strings and sensitive keys inside a diagnostic payload."""
    if _depth > 8:
        return "[truncated]"
    if obj is None or isinstance(obj, (bool, int, float)):
        return obj
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, Path):
        return redact_text(str(obj))
    if isinstance(obj, (list, tuple)):
        return [redact_payload(x, _depth + 1) for x in obj[:120]]
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            ks = str(k)
            lk = ks.lower()
            if any(part in lk for part in _SENSITIVE_KEY_PARTS):
                out[ks] = "<REDACTED>"
            else:
                out[ks] = redact_payload(v, _depth + 1)
        return out
    return redact_text(str(obj))


def _json_byte_size(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def enforce_payload_size_cap(payload: dict[str, Any], max_bytes: int = MAX_DIAG_PAYLOAD_BYTES) -> dict[str, Any]:
    """Ensure `payload` serializes to <= `max_bytes` UTF-8 JSON by trimming oldest logs/events first."""
    trimmed = redact_payload(payload)
    if not isinstance(trimmed, dict):
        return {}
    if _json_byte_size(trimmed) <= max_bytes:
        return trimmed

    # 1. Trim oldest web_events
    if isinstance(trimmed.get("web_events"), list):
        events = list(trimmed["web_events"])
        while events and _json_byte_size(trimmed) > max_bytes:
            events.pop(0)
            trimmed["web_events"] = events

    # 2. Trim oldest companion_errors
    if isinstance(trimmed.get("companion_errors"), list):
        errs = list(trimmed["companion_errors"])
        while errs and _json_byte_size(trimmed) > max_bytes:
            errs.pop(0)
            trimmed["companion_errors"] = errs

    # 3. Trim oldest lines from takeover_last_log
    if isinstance(trimmed.get("takeover_last_log"), list):
        lines = list(trimmed["takeover_last_log"])
        while lines and _json_byte_size(trimmed) > max_bytes:
            lines.pop(0)
            trimmed["takeover_last_log"] = lines
    elif isinstance(trimmed.get("takeover_last_log"), str):
        lines = trimmed["takeover_last_log"].splitlines()
        while lines and _json_byte_size(trimmed) > max_bytes:
            lines.pop(0)
            trimmed["takeover_last_log"] = "\n".join(lines)

    # 4. Truncate any remaining oversized string fields in extra / top-level
    if _json_byte_size(trimmed) > max_bytes:
        for k in list(trimmed.keys()):
            if _json_byte_size(trimmed) <= max_bytes:
                break
            v = trimmed[k]
            if isinstance(v, str) and len(v) > 256:
                trimmed[k] = v[:256] + "...[truncated]"
            elif isinstance(v, dict) and k == "extra":
                for ek in list(v.keys()):
                    if _json_byte_size(trimmed) <= max_bytes:
                        break
                    ev = v[ek]
                    if isinstance(ev, str) and len(ev) > 256:
                        v[ek] = ev[:256] + "...[truncated]"

    # 5. Final hard safeguard
    while _json_byte_size(trimmed) > max_bytes and len(trimmed) > 1:
        for drop_key in ("extra", "web_events", "companion_errors", "takeover_last_log", "fbneo_crash"):
            if drop_key in trimmed and _json_byte_size(trimmed) > max_bytes:
                trimmed.pop(drop_key, None)
        if _json_byte_size(trimmed) > max_bytes:
            break
    return trimmed


def record_companion_error(
    event_kind: str,
    err: Any,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Append a sanitized error entry to the in-memory Companion error ring buffer."""
    kind = re.sub(r"[^a-z0-9_.-]+", "_", str(event_kind or "companion_error").strip().lower())[:64] or "companion_error"
    msg = redact_text(f"{type(err).__name__}: {err}" if isinstance(err, BaseException) else str(err))[:400]
    entry: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "event_kind": kind,
        "message": msg,
    }
    if context:
        entry["context"] = redact_payload(context)
    with _RING_LOCK:
        _ERROR_RING.append(entry)
    return entry


def get_recent_companion_errors() -> list[dict[str, Any]]:
    """Return a snapshot copy of recent sanitized Companion errors."""
    with _RING_LOCK:
        return list(_ERROR_RING)


def parse_fbneo_crash_report(text: str) -> dict[str, Any]:
    """Extract ONLY safe technical metadata (RVA, exception code, blitter/audio/OS) from an FBNeo Guru Meditation log."""
    raw = str(text or "")
    out: dict[str, Any] = {}

    m_exc = _EXC_CODE_RE.search(raw)
    if m_exc:
        out["exception_code"] = "0x" + m_exc.group(1)[2:].upper().zfill(8)

    eip_val: int | None = None
    m_eip = _EIP_RE.search(raw)
    if m_eip:
        eip_val = int(m_eip.group(1), 16)
        out["eip"] = f"0x{eip_val:08X}"

    base_val: int | None = None
    m_base = _BASE_ADDR_RE.search(raw)
    if m_base:
        base_val = int(m_base.group(1), 16)
    else:
        m_range = _MODULE_RANGE_RE.search(raw)
        if m_range:
            base_val = int(m_range.group(1), 16)
    if base_val is None and eip_val is not None and 0x00400000 <= eip_val < 0x10000000:
        base_val = 0x00400000
    if base_val is not None:
        out["base_address"] = f"0x{base_val:08X}"
    if eip_val is not None and base_val is not None and eip_val >= base_val:
        out["rva"] = f"0x{eip_val - base_val:08X}"

    for key, rx in (
        ("build_date", _BUILD_DATE_RE),
        ("video_module", _VIDEO_MOD_RE),
        ("video_settings", _VIDEO_SET_RE),
        ("audio_module", _AUDIO_MOD_RE),
        ("os_build", _OS_BUILD_RE),
        ("ram_summary", _RAM_SUMMARY_RE),
    ):
        m = rx.search(raw)
        if m:
            out[key] = redact_text(m.group(1).strip())[:120]

    return out


def find_recent_fbneo_crash_log(search_dirs: list[Path], since_ts: float) -> Path | None:
    """Return the newest FBNeo crash log written after `since_ts` across `search_dirs`."""
    candidates: list[tuple[float, Path]] = []
    seen: set[Path] = set()
    patterns = ("*crash*.txt", "*crash*.log", "*guru*.txt", "fcadefbneo*.log")
    for base in search_dirs:
        for d in (base, base / "config"):
            try:
                rd = d.resolve()
            except OSError:
                continue
            if rd in seen or not rd.is_dir():
                continue
            seen.add(rd)
            for pat in patterns:
                try:
                    for p in rd.glob(pat):
                        if not p.is_file():
                            continue
                        try:
                            mt = p.stat().st_mtime
                        except OSError:
                            continue
                        if mt >= since_ts - 1.0:
                            candidates.append((mt, p))
                except OSError:
                    continue
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _read_redacted_takeover_log(data_dir: Path, max_lines: int = 40) -> list[str]:
    log_path = data_dir / "logs" / "takeover_last.log"
    if not log_path.is_file():
        return []
    try:
        raw = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    lines = [redact_text(ln.rstrip()) for ln in raw.splitlines() if ln.strip()]
    return lines[-max_lines:]


def _build_safe_env_booleans(data_dir: Path) -> dict[str, bool]:
    """Return strictly boolean-only environment flags (never raw file paths or handles)."""
    try:
        env = inspect_environment(data_dir)
    except Exception:  # noqa: BLE001
        env = {}
    try:
        from fightcade_analysis.uri_scheme import is_uri_scheme_registered

        uri_ok = bool(is_uri_scheme_registered())
    except Exception:  # noqa: BLE001
        uri_ok = False
    try:
        from fightcade_analysis.byoc_r2 import get_byoc_status

        byoc_ok = bool(get_byoc_status(data_dir).get("connected", False))
    except Exception:  # noqa: BLE001
        byoc_ok = False
    return {
        "fbneo_found": bool(env.get("fbneo_found", False)),
        "fast_fbneo_found": bool(env.get("fast_fbneo_found", False)),
        "rom_found": bool(env.get("rom_found", False)),
        "ffmpeg_found": bool(env.get("ffmpeg_found", False)),
        "has_grouflon": bool(env.get("has_grouflon", False)),
        "uri_scheme_registered": uri_ok,
        "is_frozen": bool(is_frozen_runtime()),
        "has_cloud_token": bool(get_cloud_token(data_dir)),
        "byoc_connected": byoc_ok,
        "send_diagnostics": is_diagnostics_enabled(data_dir),
    }


def _compute_fingerprint(source: str, event_kind: str, payload: dict[str, Any]) -> str:
    parts = [source, event_kind]
    crash = payload.get("fbneo_crash")
    if isinstance(crash, dict) and (crash.get("rva") or crash.get("exception_code")):
        parts.append(str(crash.get("exception_code") or ""))
        parts.append(str(crash.get("rva") or ""))
    elif isinstance(payload.get("extra"), dict) and payload["extra"].get("error"):
        parts.append(str(payload["extra"]["error"])[:120])
    elif isinstance(payload.get("companion_errors"), list) and payload["companion_errors"]:
        last_err = payload["companion_errors"][-1]
        if isinstance(last_err, dict):
            parts.append(str(last_err.get("message") or "")[:120])
    digest = hashlib.sha256("|".join(parts).encode("utf-8", errors="ignore")).hexdigest()[:16]
    return f"{source}:{event_kind}:{digest}"


def collect_diagnostic_bundle(
    data_dir: Path = DEFAULT_DATA_DIR,
    *,
    source: str = "manual",
    user_note: str = "",
    web_events: list[dict[str, Any]] | None = None,
    event_kind: str = "manual_bug_report",
    fbneo_crash: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble a redacted, size-capped diagnostic report envelope ready for `/api/diagnostics`."""
    data_root = data_dir.resolve()
    clean_source = source if source in ("fbneo", "companion", "web", "manual") else "manual"
    clean_kind = re.sub(r"[^a-z0-9_.-]+", "_", str(event_kind or "manual_bug_report").strip().lower())[:64] or "manual_bug_report"

    inner_payload: dict[str, Any] = {
        "environment": _build_safe_env_booleans(data_root),
        "takeover_last_log": _read_redacted_takeover_log(data_root),
        "companion_errors": get_recent_companion_errors(),
        "web_events": list(web_events or [])[-50:],
    }
    if fbneo_crash:
        inner_payload["fbneo_crash"] = fbneo_crash
    if extra:
        inner_payload["extra"] = extra

    capped_payload = enforce_payload_size_cap(inner_payload, MAX_DIAG_PAYLOAD_BYTES)
    fingerprint = _compute_fingerprint(clean_source, clean_kind, capped_payload)

    return {
        "source": clean_source,
        "event_kind": clean_kind,
        "app_version": get_app_version(),
        "os_info": get_os_info(),
        "fingerprint": fingerprint,
        "user_note": redact_text(str(user_note or "").strip())[:500],
        "payload": capped_payload,
    }


def _allow_auto_send(fingerprint: str, now: float | None = None) -> tuple[bool, str]:
    ts = time.monotonic() if now is None else now
    with _DEDUP_LOCK:
        # Evict timestamps older than 1 hour
        while _AUTO_SENT_TIMESTAMPS and (ts - _AUTO_SENT_TIMESTAMPS[0]) >= 3600.0:
            _AUTO_SENT_TIMESTAMPS.popleft()
        if len(_AUTO_SENT_TIMESTAMPS) >= AUTO_MAX_PER_HOUR:
            return False, "hourly_cap"
        last = _LAST_SENT_BY_FP.get(fingerprint)
        if last is not None and (ts - last) < AUTO_DEDUP_WINDOW_SECONDS:
            return False, "dedup_window"
        _LAST_SENT_BY_FP[fingerprint] = ts
        _AUTO_SENT_TIMESTAMPS.append(ts)
        return True, "ok"


def send_diagnostic_report(
    data_dir: Path = DEFAULT_DATA_DIR,
    *,
    source: str = "companion",
    event_kind: str = "companion_error",
    user_note: str = "",
    web_events: list[dict[str, Any]] | None = None,
    fbneo_crash: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
    manual: bool = False,
    async_send: bool | None = None,
    cloud_base_url: str | None = None,
    session: Any | None = None,
    timeout_s: float = 8.0,
) -> dict[str, Any]:
    """Send a redacted diagnostic report to `<cloud_base_url>/api/diagnostics`.

    - When `manual=False`: honors `is_diagnostics_enabled(data_dir)` and per-session dedup/rate caps,
      and defaults to non-blocking background thread delivery (never raising on network errors).
    - When `manual=True`: always sends synchronously on explicit user click so the UI receives `report_id`.
    """
    data_root = data_dir.resolve()
    if not manual and not is_diagnostics_enabled(data_root):
        return {"ok": False, "skipped": True, "reason": "diagnostics_disabled"}

    bundle = collect_diagnostic_bundle(
        data_root,
        source="manual" if manual else source,
        user_note=user_note,
        web_events=web_events,
        event_kind=event_kind,
        fbneo_crash=fbneo_crash,
        extra=extra,
    )

    if not manual:
        allowed, reason = _allow_auto_send(bundle["fingerprint"])
        if not allowed:
            return {"ok": False, "skipped": True, "reason": reason, "fingerprint": bundle["fingerprint"]}

    base = (cloud_base_url or get_cloud_base_url()).rstrip("/")
    url = f"{base}/api/diagnostics"
    headers = {
        "Content-Type": "application/json",
        "User-Agent": DIAG_USER_AGENT,
    }
    tok = get_cloud_token(data_root)
    if tok:
        headers["Authorization"] = f"Bearer {tok}"

    def _do_post() -> dict[str, Any]:
        sess = session if session is not None else requests
        try:
            resp = sess.post(url, json=bundle, headers=headers, timeout=timeout_s)
            data = resp.json() if getattr(resp, "content", None) else {}
            if 200 <= int(resp.status_code) < 300 and isinstance(data, dict) and data.get("ok"):
                return {
                    "ok": True,
                    "report_id": str(data.get("report_id") or ""),
                    "status_code": int(resp.status_code),
                }
            err_msg = (data.get("error") if isinstance(data, dict) else None) or f"HTTP {resp.status_code}"
            return {"ok": False, "error": str(err_msg), "status_code": int(resp.status_code)}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": redact_text(str(exc))[:200]}

    run_async = (not manual) if async_send is None else bool(async_send)
    if run_async:
        threading.Thread(target=_do_post, name="fc-diag-send", daemon=True).start()
        return {"ok": True, "queued": True, "fingerprint": bundle["fingerprint"]}

    return _do_post()
