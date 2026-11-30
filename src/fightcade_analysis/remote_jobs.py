"""Companion-side Remote Job Poller & Catalog Snapshot Sync.

Polls the Fightcade Lab Cloud Worker (`POST /api/companion/jobs/poll`) for
mobile-initiated remote jobs (`refresh_history`, `process_match`, `sync_byoc`),
executes them strictly on the user's own PC (concurrency = 1, yielding to live
Fightcade netplay), uploads rendered matches to the user's BYOC cloud storage,
and pushes compact match catalog snapshots so mobile users can browse any
Fightcade username away from home.

Hard rule: Fightcade API calls (`searchquarks`, `quark:stream`) ALWAYS run here
on the user's Companion PC — never on the Cloud Worker.
"""
from __future__ import annotations

import inspect
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import requests

from fightcade_analysis.byoc_r2 import get_byoc_status, sync_match_to_byoc
from fightcade_analysis.companion_bridge import clear_cloud_token, get_cloud_base_url, get_cloud_token
from fightcade_analysis.diagnostics import redact_text
from fightcade_analysis.match_catalog import (
    DEFAULT_DATA_DIR,
    ProcessingQueue,
    detect_default_username,
    list_matches,
    refresh_match_history,
)
from fightcade_analysis.round_renderer import mobile_manifest_path

DEFAULT_REMOTE_POLL_INTERVAL_S = 20.0
MAX_REMOTE_POLL_BACKOFF_S = 120.0
REMOTE_CATALOG_MAX_MATCHES = 60
REMOTE_PROCESS_MAX_WAIT_S = 1200.0  # 20 minutes ceiling
REMOTE_PROGRESS_HEARTBEAT_S = 15.0
DEFAULT_UA = "FightcadeLab-Companion/1.0"


def _compact_catalog_entry(m: dict[str, Any]) -> dict[str, Any] | None:
    qid = str(m.get("quark_id") or "").strip()
    if not qid:
        return None
    persp = 2 if int(m.get("perspective") or 1) == 2 else 1
    raw_status = str(m.get("status") or "unprocessed").strip().lower()
    local_status = "ready" if raw_status == "ready" else "unprocessed"
    return {
        "quark_id": qid,
        "game_id": str(m.get("game_id") or "sfiii3nr1"),
        "date": int(m.get("date") or 0),
        "date_str": str(m.get("date_str") or ""),
        "duration_s": int(float(m.get("duration_s") or 0)),
        "ranked": bool(m.get("ranked", False)),
        "perspective": persp,
        "p1_name": str(m.get("p1_name") or ""),
        "p2_name": str(m.get("p2_name") or ""),
        "p1_rank_letter": str(m.get("p1_rank_letter") or ""),
        "p2_rank_letter": str(m.get("p2_rank_letter") or ""),
        "p1_char_name": str(m.get("p1_char_name") or ""),
        "p2_char_name": str(m.get("p2_char_name") or ""),
        "p1_chars": list(m.get("p1_chars") or [])[:6],
        "p2_chars": list(m.get("p2_chars") or [])[:6],
        "self_player_name": str(m.get("self_player_name") or ""),
        "opp_player_name": str(m.get("opp_player_name") or ""),
        "self_rank_letter": str(m.get("self_rank_letter") or ""),
        "opp_rank_letter": str(m.get("opp_rank_letter") or ""),
        "self_char_name": str(m.get("self_char_name") or ""),
        "opp_char_name": str(m.get("opp_char_name") or ""),
        "self_chars": list(m.get("self_chars") or [])[:6],
        "opp_chars": list(m.get("opp_chars") or [])[:6],
        "self_score": m.get("self_score"),
        "opp_score": m.get("opp_score"),
        "p1_score": m.get("p1_score"),
        "p2_score": m.get("p2_score"),
        "round_count": int(m.get("round_count") or 0),
        "local_status": local_status,
        "has_overlay_data": bool(m.get("has_overlay_data", False)),
    }


def _count_local_manifest_rounds(quark_id: str, data_dir: Path) -> int:
    """Safely count rendered round entries with MP4s present in local `manifest.json` (0 on missing/transient read error)."""
    mf_path = mobile_manifest_path(quark_id, data_dir=data_dir)
    if not mf_path.is_file():
        return 0
    try:
        doc = json.loads(mf_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(doc, dict):
        return 0
    rounds = doc.get("rounds")
    if not isinstance(rounds, list) or not rounds:
        return 0
    rep_dir = mf_path.parent
    ready = 0
    for r in rounds:
        if not isinstance(r, dict):
            continue
        rid = int(r.get("round_id") or 0)
        if rid < 1:
            continue
        fname = str(r.get("filename") or f"r{rid:02d}.mp4")
        if (rep_dir / fname).is_file():
            ready += 1
    return ready


def _call_sync_match(
    sync_match_fn: Callable[..., dict[str, Any]],
    quark_id: str,
    *,
    data_dir: Path,
    session: requests.Session | None,
    skip_keys: set[str] | None = None,
    in_progress: bool | None = None,
) -> dict[str, Any]:
    """Invoke `sync_match_fn` passing `skip_keys`/`in_progress` when accepted by its signature."""
    kwargs: dict[str, Any] = {"data_dir": data_dir, "session": session}
    try:
        sig = inspect.signature(sync_match_fn)
        has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        if "skip_keys" in sig.parameters or has_varkw:
            kwargs["skip_keys"] = set(skip_keys) if skip_keys else set()
        if "in_progress" in sig.parameters or has_varkw:
            kwargs["in_progress"] = in_progress
    except (TypeError, ValueError):
        pass
    return sync_match_fn(quark_id, **kwargs)


def _is_match_rendered_locally(quark_id: str, data_dir: Path) -> bool:
    """Return True if a complete mobile manifest and at least one round MP4 exist on disk."""
    mf_path = mobile_manifest_path(quark_id, data_dir=data_dir)
    if not mf_path.is_file():
        return False
    try:
        doc = json.loads(mf_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return False
    if not isinstance(doc, dict) or doc.get("in_progress"):
        return False
    rounds = doc.get("rounds")
    if not isinstance(rounds, list) or not rounds:
        return False
    rep_dir = mf_path.parent
    for r in rounds:
        if not isinstance(r, dict):
            continue
        rid = int(r.get("round_id") or 0)
        fname = str(r.get("filename") or (f"r{rid:02d}.mp4" if rid >= 1 else ""))
        if fname and (rep_dir / fname).is_file():
            return True
    return False


def push_catalog_snapshot_to_cloud(
    username: str | None = None,
    *,
    data_dir: Path = DEFAULT_DATA_DIR,
    is_default_user: bool | None = None,
    session: requests.Session | None = None,
    timeout_s: float = 10.0,
) -> dict[str, Any]:
    """Push a compact match catalog snapshot (up to 60 sets) to `PUT /api/companion/catalog`.

    Best-effort & non-fatal when offline, unpaired, or BYOC is not connected.
    """
    data_root = data_dir.resolve()
    cloud_token = get_cloud_token(data_root)
    if not cloud_token:
        return {"ok": False, "skipped": True, "reason": "cloud_not_connected"}

    try:
        byoc_st = get_byoc_status(data_root, session=session)
    except Exception:  # noqa: BLE001
        byoc_st = {"connected": False}
    if not byoc_st.get("connected"):
        return {"ok": False, "skipped": True, "reason": "byoc_not_connected"}

    default_uname = detect_default_username(data_root)
    uname = str(username or "").strip() or default_uname
    if not uname:
        return {"ok": False, "skipped": True, "reason": "no_username"}

    eff_is_default = (
        bool(is_default_user)
        if is_default_user is not None
        else bool(default_uname and uname.lower() == default_uname.lower())
    )

    try:
        listing = list_matches(username=uname, data_dir=data_root)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": redact_text(str(exc))}

    raw_matches = listing.get("matches") or []
    compact: list[dict[str, Any]] = []
    for item in raw_matches:
        if len(compact) >= REMOTE_CATALOG_MAX_MATCHES:
            break
        if isinstance(item, dict):
            entry = _compact_catalog_entry(item)
            if entry is not None:
                compact.append(entry)

    last_refreshed = str(listing.get("last_refreshed") or datetime.now(timezone.utc).isoformat(timespec="seconds"))
    base_url = get_cloud_base_url().rstrip("/")
    url = f"{base_url}/api/companion/catalog"
    http = session or requests
    try:
        resp = http.put(
            url,
            headers={
                "Authorization": f"Bearer {cloud_token}",
                "Content-Type": "application/json",
                "User-Agent": DEFAULT_UA,
            },
            json={
                "username": uname,
                "is_default_user": eff_is_default,
                "last_refreshed": last_refreshed,
                "matches": compact,
            },
            timeout=timeout_s,
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": redact_text(str(exc))}

    if resp.status_code == 401:
        clear_cloud_token(data_root)
        return {"ok": False, "unauthorized": True, "status": 401}
    if resp.status_code >= 400:
        return {"ok": False, "status": resp.status_code, "error": redact_text(resp.text[:240])}
    try:
        data = resp.json()
    except Exception:  # noqa: BLE001
        data = {"ok": True}
    return data if isinstance(data, dict) else {"ok": True}


def trigger_background_catalog_push(
    username: str | None = None,
    *,
    data_dir: Path = DEFAULT_DATA_DIR,
    is_default_user: bool | None = None,
) -> bool:
    """Kick off a non-blocking daemon thread pushing a catalog snapshot to Cloud D1."""
    data_root = data_dir.resolve()
    if not get_cloud_token(data_root):
        return False

    def _run() -> None:
        try:
            push_catalog_snapshot_to_cloud(
                username,
                data_dir=data_root,
                is_default_user=is_default_user,
            )
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=_run, name="remote-catalog-push", daemon=True).start()
    return True


def _patch_remote_job(
    job_id: str,
    fields: dict[str, Any],
    *,
    data_dir: Path,
    cloud_token: str,
    session: requests.Session | None = None,
    timeout_s: float = 10.0,
) -> dict[str, Any] | None:
    base_url = get_cloud_base_url().rstrip("/")
    url = f"{base_url}/api/companion/jobs/{job_id}"
    http = session or requests
    try:
        resp = http.patch(
            url,
            headers={
                "Authorization": f"Bearer {cloud_token}",
                "Content-Type": "application/json",
                "User-Agent": DEFAULT_UA,
            },
            json=fields,
            timeout=timeout_s,
        )
        if resp.status_code == 401:
            clear_cloud_token(data_dir)
            return None
        if resp.status_code < 400:
            doc = resp.json()
            return doc if isinstance(doc, dict) else None
    except Exception:  # noqa: BLE001
        pass
    return None


def execute_remote_job(
    job: dict[str, Any],
    *,
    data_dir: Path = DEFAULT_DATA_DIR,
    proc_queue: ProcessingQueue | None = None,
    is_live_match_fn: Callable[[], bool] | None = None,
    refresh_fn: Callable[..., dict[str, Any]] = refresh_match_history,
    sync_match_fn: Callable[..., dict[str, Any]] = sync_match_to_byoc,
    push_catalog_fn: Callable[..., dict[str, Any]] = push_catalog_snapshot_to_cloud,
    session: requests.Session | None = None,
    poll_interval_s: float = 2.5,
    max_wait_s: float = REMOTE_PROCESS_MAX_WAIT_S,
    clock_fn: Callable[[], float] = time.monotonic,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Execute one claimed remote job end-to-end and report progress/completion back to Cloud."""
    data_root = data_dir.resolve()
    job_id = str(job.get("id") or "").strip()
    kind = str(job.get("kind") or "").strip().lower()
    cloud_token = get_cloud_token(data_root)
    if not job_id or not cloud_token:
        return {"ok": False, "error": "Missing job_id or cloud_token"}

    def _patch(**kwargs: Any) -> None:
        _patch_remote_job(
            job_id,
            kwargs,
            data_dir=data_root,
            cloud_token=cloud_token,
            session=session,
        )

    def _push_relevant_catalogs(target_uname: str) -> None:
        pushed: set[str] = set()
        default_u = detect_default_username(data_root)
        if target_uname:
            try:
                push_catalog_fn(target_uname, data_dir=data_root, session=session)
                pushed.add(target_uname.lower())
            except Exception:  # noqa: BLE001
                pass
        if default_u and default_u.lower() not in pushed:
            try:
                push_catalog_fn(default_u, data_dir=data_root, is_default_user=True, session=session)
            except Exception:  # noqa: BLE001
                pass

    try:
        if kind == "refresh_history":
            target_uname = str(job.get("target_username") or "").strip()
            if not target_uname:
                raise ValueError("Missing target_username for refresh_history job")
            payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
            load_older = bool(payload.get("load_older", False))
            _patch(status="running", message=f"Fetching Fightcade matches for {target_uname}...")

            res = refresh_fn(target_uname, load_older=load_older, data_dir=data_root)
            push_catalog_fn(target_uname, data_dir=data_root, session=session)

            result_summary = {
                "username": str(res.get("username") or target_uname),
                "fetched": int(res.get("fetched") or 0),
                "added": int(res.get("added") or 0),
                "total": int(res.get("total") or 0),
            }
            _patch(
                status="done",
                message=f"Updated matches for {result_summary['username']}",
                result=result_summary,
            )
            return {"ok": True, "kind": kind, "result": result_summary}

        if kind == "sync_byoc":
            qid = str(job.get("quark_id") or "").strip()
            if not qid:
                raise ValueError("Missing quark_id for sync_byoc job")
            target_uname = str(job.get("target_username") or "").strip()
            _patch(status="running", message="Uploading match to cloud storage...")
            sync_res = sync_match_fn(qid, data_dir=data_root, session=session)
            _push_relevant_catalogs(target_uname)
            result_summary = {
                "quark_id": qid,
                "synced": True,
                "bytes": int(sync_res.get("bytes") or sync_res.get("total_bytes") or 0) if isinstance(sync_res, dict) else 0,
            }
            _patch(status="done", message="Ready to watch", result=result_summary)
            return {"ok": True, "kind": kind, "result": result_summary}

        if kind == "process_match":
            qid = str(job.get("quark_id") or "").strip()
            if not qid:
                raise ValueError("Missing quark_id for process_match job")
            persp = 2 if int(job.get("perspective") or 1) == 2 else 1
            target_uname = str(job.get("target_username") or "").strip()

            uploaded_keys: set[str] = set()
            synced_rounds = 0
            already_rendered = _is_match_rendered_locally(qid, data_root)
            if already_rendered:
                _patch(
                    status="running",
                    message="Already rendered on PC: uploading to cloud storage...",
                )
            else:
                if proc_queue is None:
                    raise RuntimeError("PC processing queue is unavailable")
                _patch(status="running", message="Queued on PC for replay rendering...")
                proc_queue.enqueue(qid, perspective=persp, source="remote")

                start_t = float(clock_fn())
                last_sent_sig: tuple[int, int, str, int] | None = None
                last_heartbeat = start_t

                while True:
                    now_t = float(clock_fn())
                    if now_t - start_t > max_wait_s:
                        raise TimeoutError("Match processing timed out on PC")

                    local_job = proc_queue.jobs_by_quark().get(qid)
                    if local_job is None:
                        if _is_match_rendered_locally(qid, data_root):
                            break
                        raise RuntimeError("Local processing job disappeared before completion")

                    state = str(local_job.get("state") or "").lower()
                    p_done = int(local_job.get("progress_done") or 0)
                    p_total = int(local_job.get("progress_total") or 0)
                    msg = str(local_job.get("message") or "Processing on PC...")
                    if is_live_match_fn and is_live_match_fn() and state == "paused":
                        msg = "Paused while live Fightcade match is active"

                    if state == "error":
                        err_txt = str(local_job.get("error") or "Match processing failed on PC")
                        raise RuntimeError(err_txt)
                    if state == "done":
                        _patch(
                            status="running",
                            progress_done=p_done,
                            progress_total=p_total,
                            message="Rendered on PC: finalizing cloud storage sync...",
                            result={"synced_rounds": synced_rounds, "in_progress": True} if synced_rounds > 0 else {},
                        )
                        break

                    # Progressive per-round eager upload: as soon as Round 1+ finishes locally, upload delta & publish in_progress=True
                    avail_rounds = _count_local_manifest_rounds(qid, data_root)
                    if avail_rounds > synced_rounds:
                        try:
                            prog_res = _call_sync_match(
                                sync_match_fn,
                                qid,
                                data_dir=data_root,
                                session=session,
                                skip_keys=uploaded_keys,
                                in_progress=True,
                            )
                            if isinstance(prog_res, dict):
                                uploaded_keys.update(str(k) for k in (prog_res.get("all_keys") or []) if k)
                                synced_rounds = max(synced_rounds, int(prog_res.get("round_count") or avail_rounds))
                            else:
                                synced_rounds = max(synced_rounds, avail_rounds)
                            _patch(
                                status="running",
                                progress_done=p_done,
                                progress_total=p_total,
                                message=msg,
                                result={"synced_rounds": synced_rounds, "in_progress": True},
                            )
                            last_sent_sig = (p_done, p_total, msg, synced_rounds)
                            last_heartbeat = now_t
                        except Exception:  # noqa: BLE001
                            # Non-fatal mid-stream upload hiccup: keep rendering and retry on next round or final sync
                            pass

                    sig = (p_done, p_total, msg, synced_rounds)
                    if sig != last_sent_sig or (now_t - last_heartbeat) >= REMOTE_PROGRESS_HEARTBEAT_S:
                        patch_kw: dict[str, Any] = {
                            "status": "running",
                            "progress_done": p_done,
                            "progress_total": p_total,
                            "message": msg,
                        }
                        if synced_rounds > 0:
                            patch_kw["result"] = {"synced_rounds": synced_rounds, "in_progress": True}
                        _patch(**patch_kw)
                        last_sent_sig = sig
                        last_heartbeat = now_t

                    sleep_fn(poll_interval_s)

            # Final synchronous BYOC sync (uploads any remaining rounds & flips in_progress=False)
            _patch(
                status="running",
                message="Finalizing cloud storage sync..." if synced_rounds > 0 else "Uploading match to cloud storage...",
            )
            sync_res = _call_sync_match(
                sync_match_fn,
                qid,
                data_dir=data_root,
                session=session,
                skip_keys=uploaded_keys,
                in_progress=False,
            )
            final_rounds = max(
                synced_rounds,
                int(sync_res.get("round_count") or 0) if isinstance(sync_res, dict) else 0,
            )
            _push_relevant_catalogs(target_uname)
            result_summary = {
                "quark_id": qid,
                "synced": True,
                "synced_rounds": final_rounds,
                "in_progress": False,
                "skipped_render": already_rendered,
                "bytes": int(sync_res.get("bytes") or sync_res.get("total_bytes") or 0) if isinstance(sync_res, dict) else 0,
            }
            _patch(status="done", message="Ready to watch", result=result_summary)
            return {"ok": True, "kind": kind, "result": result_summary}

        raise ValueError(f"Unsupported remote job kind: {kind!r}")
    except Exception as exc:  # noqa: BLE001
        safe_err = redact_text(str(exc) or type(exc).__name__).strip()
        if not safe_err:
            safe_err = "Remote job failed on PC"
        safe_err = safe_err[:280]
        _patch(status="error", error_message=safe_err, message=safe_err)
        return {"ok": False, "kind": kind, "error": safe_err}


class RemoteJobPoller:
    """Background daemon polling Cloud for mobile-initiated remote jobs."""

    def __init__(
        self,
        *,
        data_dir: Path = DEFAULT_DATA_DIR,
        proc_queue: ProcessingQueue | None = None,
        is_live_match_fn: Callable[[], bool] | None = None,
        interval_s: float = DEFAULT_REMOTE_POLL_INTERVAL_S,
        max_backoff_s: float = MAX_REMOTE_POLL_BACKOFF_S,
        session: requests.Session | None = None,
        execute_fn: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        self.data_dir = data_dir.resolve()
        self.proc_queue = proc_queue
        self._is_live_match_fn = is_live_match_fn
        self.interval_s = max(1.0, float(interval_s))
        self.max_backoff_s = max(self.interval_s, float(max_backoff_s))
        self._session = session
        self._execute_fn = execute_fn
        self._stop_evt = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._consecutive_errors = 0

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_evt.clear()
            self._thread = threading.Thread(target=self._run, name="remote-job-poller", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop_evt.set()
        with self._lock:
            t = self._thread
        if t is not None and t.is_alive():
            t.join(timeout=3.0)

    def poll_once(self) -> dict[str, Any]:
        """Perform a single poll cycle; execute claimed job if one is returned."""
        cloud_token = get_cloud_token(self.data_dir)
        if not cloud_token:
            return {"ok": True, "skipped": True, "reason": "no_cloud_token"}

        byoc_st = get_byoc_status(self.data_dir, session=self._session)
        if not byoc_st.get("connected"):
            return {"ok": True, "skipped": True, "reason": "byoc_not_connected"}

        busy = bool(self._is_live_match_fn and self._is_live_match_fn())
        base_url = get_cloud_base_url().rstrip("/")
        url = f"{base_url}/api/companion/jobs/poll"
        http = self._session or requests
        resp = http.post(
            url,
            headers={
                "Authorization": f"Bearer {cloud_token}",
                "Content-Type": "application/json",
                "User-Agent": DEFAULT_UA,
            },
            json={"busy_in_match": busy},
            timeout=10.0,
        )
        if resp.status_code == 401:
            clear_cloud_token(self.data_dir)
            return {"ok": False, "unauthorized": True, "status": 401}
        if resp.status_code >= 400:
            raise RuntimeError(f"Poll failed with HTTP {resp.status_code}")

        doc = resp.json() if resp.content else {}
        if not isinstance(doc, dict):
            return {"ok": True, "executed": False}
        job = doc.get("job")
        if not isinstance(job, dict) or not job.get("id"):
            return {
                "ok": True,
                "executed": False,
                "held_for_live_match": bool(doc.get("held_for_live_match", False)),
            }

        if self._execute_fn is not None:
            exec_res = self._execute_fn(job)
        else:
            exec_res = execute_remote_job(
                job,
                data_dir=self.data_dir,
                proc_queue=self.proc_queue,
                is_live_match_fn=self._is_live_match_fn,
                session=self._session,
            )
        return {"ok": True, "executed": True, "job_id": job.get("id"), "exec_result": exec_res}

    def _run(self) -> None:
        # Initial best-effort catalog push shortly after startup so mobile has fresh data immediately
        if not self._stop_evt.wait(3.0):
            try:
                default_u = detect_default_username(self.data_dir)
                if default_u:
                    push_catalog_snapshot_to_cloud(
                        default_u,
                        data_dir=self.data_dir,
                        is_default_user=True,
                        session=self._session,
                    )
            except Exception:  # noqa: BLE001
                pass

        while not self._stop_evt.is_set():
            wait_s = self.interval_s
            try:
                res = self.poll_once()
                self._consecutive_errors = 0
                if res.get("executed"):
                    # Drain any additional queued remote jobs promptly
                    wait_s = 0.5
            except Exception:  # noqa: BLE001
                self._consecutive_errors += 1
                wait_s = min(self.max_backoff_s, self.interval_s * (2 ** min(self._consecutive_errors, 4)))
            self._stop_evt.wait(wait_s)
