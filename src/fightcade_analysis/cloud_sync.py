"""Lightweight automatic bidirectional metadata delta sync (PC Companion <-> Cloud D1).

Syncs text metadata only (moment notes, set takeaway notes, unified playlists & focuses,
and delete tombstones) whenever the Companion is paired with a `cloud_token` -- even if
Personal Cloud Storage (BYOC R2 video sync) is not configured.

Never overwrites shared R2 artifacts or turns private moments into unlisted shares.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import time
from typing import Any, Callable

import requests

from fightcade_analysis.annotations import (
    _ANN_LOCK,
    VALID_KINDS,
    annotations_jsonl_path,
    set_notes_jsonl_path,
)
from fightcade_analysis.clip_renderer import DEFAULT_DATA_DIR
from fightcade_analysis.companion_bridge import clear_cloud_token, get_cloud_base_url, get_cloud_token
from fightcade_analysis.fetch_replays import DEFAULT_UA
from fightcade_analysis.match_catalog import detect_default_username
from fightcade_analysis.playlists import (
    _PLAYLISTS_LOCK,
    _load_records_unlocked,
    _normalize_playlist,
    playlists_jsonl_path,
)
from fightcade_analysis.select_queue import _read_jsonl, _write_jsonl_atomic

_SYNC_STATE_LOCK = threading.Lock()
_SYNC_FLIGHT_LOCK = threading.Lock()
_DEBOUNCE_LOCK = threading.Lock()
_DEBOUNCE_TIMERS: dict[str, threading.Timer] = {}
_ONDEMAND_LOCK = threading.Lock()
_ONDEMAND_LAST_RUN: dict[str, float] = {}

_CLOUD_VALID_KINDS: frozenset[str] = frozenset({"mistake", "question", "good_play", "opp_habit", "note", "response"})
_LOCAL_VALID_PL_KINDS: frozenset[str] = frozenset({"drill", "study", "matchup", "pro_reel"})
_RESPONSE_META_KEYS: tuple[str, ...] = (
    "hp_delta_self",
    "hp_delta_opp",
    "self_ko",
    "opp_ko",
    "frame_count",
    "self_hp_start",
    "self_hp_end",
    "opp_hp_start",
    "opp_hp_end",
)


def _extract_response_meta(rec: dict[str, Any]) -> dict[str, int]:
    out: dict[str, int] = {}
    nested = rec.get("response_meta")
    sources = [nested, rec] if isinstance(nested, dict) else [rec]
    for src in sources:
        for k in _RESPONSE_META_KEYS:
            if k in out:
                continue
            val = src.get(k)
            if val not in (None, ""):
                try:
                    out[k] = int(val)
                except (TypeError, ValueError):
                    pass
    return out


def _normalize_coaching_replies(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for r in raw:
        if not isinstance(r, dict):
            continue
        rid = str(r.get("id") or "").strip()
        body = str(r.get("body") or "").strip()
        if not rid and not body:
            continue
        gf = r.get("game_frame")
        try:
            gf_int = int(gf) if gf not in (None, "") else None
        except (TypeError, ValueError):
            gf_int = None
        out.append(
            {
                "id": rid,
                "author_name": str(r.get("author_name") or "Player").strip() or "Player",
                "author_avatar": r.get("author_avatar") or None,
                "game_frame": gf_int,
                "body": body,
                "created_at": str(r.get("created_at") or ""),
            }
        )
    return out


def _replies_fingerprint(replies: Any) -> list[tuple[str, str, int | None, str]]:
    norm = _normalize_coaching_replies(replies)
    return [(r["id"], r["created_at"], r["game_frame"], r["body"]) for r in norm]


def sync_state_path(data_dir: Path = DEFAULT_DATA_DIR) -> Path:
    return data_dir.resolve() / "selections" / "sync_state.json"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _to_utc_iso(raw: Any, fallback: str | None = None) -> str:
    """Normalize local naive or offset ISO timestamps into canonical UTC ISO-8601 (`...Z`) for LWW."""
    s = str(raw or "").strip()
    if not s:
        return fallback or _utc_now_iso()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.astimezone(timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    except ValueError:
        return fallback or _utc_now_iso()


def _load_sync_state(data_dir: Path) -> dict[str, Any]:
    path = sync_state_path(data_dir)
    if not path.is_file():
        return {"last_sync_at": None, "tombstones": {"moment": {}, "playlist": {}}}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            raise ValueError("Invalid sync_state.json")
        tombs = doc.get("tombstones")
        if not isinstance(tombs, dict):
            tombs = {}
        return {
            "last_sync_at": doc.get("last_sync_at") or None,
            "tombstones": {
                "moment": dict(tombs.get("moment") or {}) if isinstance(tombs.get("moment"), dict) else {},
                "playlist": dict(tombs.get("playlist") or {}) if isinstance(tombs.get("playlist"), dict) else {},
            },
        }
    except Exception:  # noqa: BLE001
        return {"last_sync_at": None, "tombstones": {"moment": {}, "playlist": {}}}


def _save_sync_state(state: dict[str, Any], data_dir: Path) -> None:
    path = sync_state_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def reset_sync_cursor(
    data_dir: Path = DEFAULT_DATA_DIR,
    *,
    clear_tombstones: bool = False,
) -> dict[str, Any]:
    """Reset `last_sync_at` (and optionally stale cross-account tombstones) in `sync_state.json`."""
    with _SYNC_STATE_LOCK:
        st = _load_sync_state(data_dir)
        st["last_sync_at"] = None
        if clear_tombstones:
            st["tombstones"] = {"moment": {}, "playlist": {}}
        _save_sync_state(st, data_dir)
        return st


def record_local_tombstone(
    entity_type: str,
    local_id: str,
    data_dir: Path = DEFAULT_DATA_DIR,
    *,
    cloud_id: str | None = None,
) -> dict[str, Any]:
    """Record a local delete tombstone so the next metadata sync soft-deletes the record in D1."""
    etype = "playlist" if str(entity_type).strip().lower() in ("playlist", "focus", "goal", "focus_goal") else "moment"
    lid = str(local_id or "").strip()
    if not lid:
        return {}
    entry = {
        "deleted_at": _utc_now_iso(),
        "cloud_id": str(cloud_id or "").strip() or None,
    }
    with _SYNC_STATE_LOCK:
        st = _load_sync_state(data_dir)
        st["tombstones"][etype][lid] = entry
        _save_sync_state(st, data_dir)
    return entry


def _map_outgoing_kind(raw_kind: Any) -> str:
    k = str(raw_kind or "note").strip().lower()
    return k if k in _CLOUD_VALID_KINDS else "note"


def _map_incoming_pl_kind(raw_kind: Any) -> str:
    k = str(raw_kind or "drill").strip().lower()
    return k if k in _LOCAL_VALID_PL_KINDS else "drill"


def sync_metadata_with_cloud(
    data_dir: Path = DEFAULT_DATA_DIR,
    *,
    session: Any | None = None,
    cloud_base_url: str | None = None,
    timeout_s: float = 15.0,
) -> dict[str, Any]:
    """Perform one bidirectional LWW metadata delta sync against `POST /api/sync/metadata`.

    Strictly non-fatal: returns `{ok: False, ...}` if unpaired or offline.
    """
    data_root = data_dir.resolve()
    cloud_token = get_cloud_token(data_root)
    if not cloud_token:
        return {"ok": False, "skipped": True, "reason": "cloud_not_connected"}

    if not _SYNC_FLIGHT_LOCK.acquire(blocking=False):
        return {"ok": True, "skipped": True, "reason": "already_syncing"}

    try:
        with _SYNC_STATE_LOCK:
            sync_state = _load_sync_state(data_root)
        last_sync_at: str | None = sync_state.get("last_sync_at")
        mom_tombs: dict[str, dict[str, Any]] = dict(sync_state["tombstones"]["moment"])
        pl_tombs: dict[str, dict[str, Any]] = dict(sync_state["tombstones"]["playlist"])

        # 1. Gather local records modified since last_sync_at (or all on first sync)
        with _ANN_LOCK:
            local_anns = _read_jsonl(annotations_jsonl_path(data_root))
            local_set_notes = _read_jsonl(set_notes_jsonl_path(data_root))
        with _PLAYLISTS_LOCK:
            local_pls = _load_records_unlocked(data_root)

        def _is_changed(ts_raw: Any) -> bool:
            if not last_sync_at:
                return True
            return _to_utc_iso(ts_raw) > last_sync_at

        # Build local_id -> cloud_moment_id hint map up-front for response parent & playlist item resolution
        ann_cloud_map = {
            str(a.get("id")): str(a.get("cloud_moment_id"))
            for a in local_anns
            if a.get("id") and a.get("cloud_moment_id")
        }

        push_moments: list[dict[str, Any]] = []
        for a in local_anns:
            aid = str(a.get("id") or "").strip()
            qid = str(a.get("quark_id") or "").strip()
            if not aid or not qid:
                continue
            if not _is_changed(a.get("updated_at") or a.get("created_at")):
                continue
            is_resp = str(a.get("source") or "").strip().lower() == "takeover_response" or str(a.get("kind") or "").strip().lower() == "response"
            parent_local_id = str(a.get("parent_moment_id") or "").strip() or None
            mom_payload: dict[str, Any] = {
                "local_id": aid,
                "cloud_moment_id": a.get("cloud_moment_id") or None,
                "quark_id": qid,
                "round_id": max(1, int(a.get("round_id") or 1)),
                "perspective": 2 if int(a.get("perspective") or 1) == 2 else 1,
                "start_gf": int(a.get("start_gf") or 0),
                "end_gf": int(a.get("end_gf") or 0),
                "anchor_gf": int(a.get("anchor_gf") or a.get("start_gf") or 0),
                "kind": "response" if is_resp else _map_outgoing_kind(a.get("kind")),
                "source": "takeover_response" if is_resp else "annotation",
                "parent_moment_id": parent_local_id,
                "parent_local_id": parent_local_id,
                "parent_cloud_id": ann_cloud_map.get(parent_local_id) if parent_local_id else None,
                "note": str(a.get("note") or ""),
                "tags": list(a.get("tags") or []),
                "created_at": _to_utc_iso(a.get("created_at") or a.get("updated_at")),
                "updated_at": _to_utc_iso(a.get("updated_at") or a.get("created_at")),
            }
            if is_resp:
                resp_meta = _extract_response_meta(a)
                if resp_meta:
                    mom_payload["response_meta"] = resp_meta
                if a.get("byoc_response_clip_key"):
                    mom_payload["response_clip_key"] = str(a["byoc_response_clip_key"])
                if a.get("byoc_response_overlay_key"):
                    mom_payload["response_overlay_key"] = str(a["byoc_response_overlay_key"])
            push_moments.append(mom_payload)

        pushed_mom_tomb_keys: list[str] = []
        for lid, tinfo in mom_tombs.items():
            del_at = _to_utc_iso((tinfo or {}).get("deleted_at"))
            push_moments.append(
                {
                    "local_id": lid,
                    "cloud_moment_id": (tinfo or {}).get("cloud_id") or None,
                    "deleted_at": del_at,
                    "updated_at": del_at,
                }
            )
            pushed_mom_tomb_keys.append(lid)

        push_set_notes: list[dict[str, Any]] = []
        for sn in local_set_notes:
            qid = str(sn.get("quark_id") or "").strip()
            if not qid:
                continue
            if not _is_changed(sn.get("updated_at")):
                continue
            push_set_notes.append(
                {
                    "quark_id": qid,
                    "note": str(sn.get("note") or ""),
                    "tags": list(sn.get("tags") or []),
                    "updated_at": _to_utc_iso(sn.get("updated_at")),
                }
            )

        push_playlists: list[dict[str, Any]] = []
        for pl in local_pls:
            pid = str(pl.get("id") or "").strip()
            if not pid:
                continue
            if not _is_changed(pl.get("updated_at") or pl.get("created_at")):
                continue
            items_out: list[dict[str, Any]] = []
            for it in pl.get("items") or []:
                if not isinstance(it, dict):
                    continue
                iid = str(it.get("item_id") or "").strip()
                items_out.append(
                    {
                        "item_id": iid,
                        "cloud_moment_id": ann_cloud_map.get(iid) or None,
                        "source": str(it.get("source") or "moment"),
                        "quark_id": str(it.get("quark_id") or ""),
                        "round_id": max(1, int(it.get("round_id") or 1)),
                        "perspective": 2 if int(it.get("perspective") or 1) == 2 else 1,
                        "start_gf": int(it.get("start_gf") or 0),
                        "end_gf": int(it.get("end_gf") or 0),
                        "anchor_gf": int(it.get("anchor_gf") or 0),
                        "label": str(it.get("label") or ""),
                        "note": str(it.get("note") or ""),
                        "tags": list(it.get("tags") or []),
                    }
                )
            push_playlists.append(
                {
                    "local_id": pid,
                    "name": str(pl.get("name") or ""),
                    "description": str(pl.get("description") or ""),
                    "kind": "focus" if pl.get("is_focus") else str(pl.get("kind") or "drill"),
                    "is_focus": bool(pl.get("is_focus", False)),
                    "focus_status": pl.get("focus_status") if pl.get("is_focus") else None,
                    "matchup_char": str(pl.get("matchup_char") or ""),
                    "tags": list(pl.get("tags") or []),
                    "source_insight_id": pl.get("source_insight_id") or None,
                    "trend_hint": str(pl.get("trend_hint") or ""),
                    "graduated_at": _to_utc_iso(pl["graduated_at"]) if pl.get("graduated_at") else None,
                    "items": items_out,
                    "created_at": _to_utc_iso(pl.get("created_at") or pl.get("updated_at")),
                    "updated_at": _to_utc_iso(pl.get("updated_at") or pl.get("created_at")),
                }
            )

        pushed_pl_tomb_keys: list[str] = []
        for lid, tinfo in pl_tombs.items():
            del_at = _to_utc_iso((tinfo or {}).get("deleted_at"))
            push_playlists.append(
                {
                    "local_id": lid,
                    "deleted_at": del_at,
                    "updated_at": del_at,
                }
            )
            pushed_pl_tomb_keys.append(lid)

        # 2. POST delta to Cloud Worker
        base_url = (cloud_base_url or get_cloud_base_url()).rstrip("/")
        sess = session or requests.Session()
        headers = {
            "Authorization": f"Bearer {cloud_token}",
            "Content-Type": "application/json",
            "User-Agent": DEFAULT_UA,
        }
        try:
            resp = sess.request(
                "POST",
                f"{base_url}/api/sync/metadata",
                json={
                    "since": last_sync_at,
                    "moments": push_moments[:500],
                    "set_notes": push_set_notes[:500],
                    "playlists": push_playlists[:500],
                },
                headers=headers,
                timeout=timeout_s,
            )
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"Cloud sync unreachable: {exc}"}

        status = int(getattr(resp, "status_code", 500))
        try:
            res_data = resp.json()
        except Exception:  # noqa: BLE001
            res_data = {"ok": False, "error": f"HTTP {status}"}
        if status >= 400 or not isinstance(res_data, dict) or res_data.get("ok") is False:
            err_text = str((res_data or {}).get("error") or f"Sync failed (HTTP {status})")
            if status == 401:
                clear_cloud_token(data_root)
            if status >= 500:
                try:
                    from fightcade_analysis.diagnostics import record_companion_error, send_diagnostic_report

                    record_companion_error("cloud_sync_5xx", err_text, context={"status_code": status})
                    send_diagnostic_report(
                        data_root,
                        source="companion",
                        event_kind="cloud_sync_5xx",
                        extra={"status_code": status, "error": err_text},
                        manual=False,
                    )
                except Exception:  # noqa: BLE001
                    pass
            return {
                "ok": False,
                "status_code": status,
                "error": err_text,
            }

        server_time = str(res_data.get("server_time") or _utc_now_iso())
        in_moments = res_data.get("moments") if isinstance(res_data.get("moments"), list) else []
        in_set_notes = res_data.get("set_notes") if isinstance(res_data.get("set_notes"), list) else []
        in_playlists = res_data.get("playlists") if isinstance(res_data.get("playlists"), list) else []

        default_owner = detect_default_username(data_root)
        pulled_moments = 0
        deleted_moments = 0
        pulled_set_notes = 0
        pulled_playlists = 0
        deleted_playlists = 0
        updated_replies = 0
        cloud_to_local_moment_id: dict[str, str] = {}

        # 3. Merge incoming moments & set_notes atomically under _ANN_LOCK
        with _ANN_LOCK:
            ann_path = annotations_jsonl_path(data_root)
            cur_anns = _read_jsonl(ann_path)
            by_id: dict[str, int] = {str(a.get("id")): i for i, a in enumerate(cur_anns) if a.get("id")}
            by_cloud: dict[str, int] = {
                str(a.get("cloud_moment_id")): i
                for i, a in enumerate(cur_anns)
                if a.get("cloud_moment_id")
            }
            for a in cur_anns:
                if a.get("id") and a.get("cloud_moment_id"):
                    cloud_to_local_moment_id[str(a["cloud_moment_id"])] = str(a["id"])

            deleted_indices: set[int] = set()
            anns_changed = False

            # Process non-response moments first so cloud_to_local_moment_id is populated for response parents
            def _is_cm_resp(item: Any) -> bool:
                if not isinstance(item, dict):
                    return False
                return (
                    str(item.get("source") or "").strip().lower() == "takeover_response"
                    or str(item.get("kind") or "").strip().lower() == "response"
                )

            ordered_in_moments = [
                *[x for x in in_moments if not _is_cm_resp(x)],
                *[x for x in in_moments if _is_cm_resp(x)],
            ]

            for cm in ordered_in_moments:
                if not isinstance(cm, dict):
                    continue
                cm_id = str(cm.get("id") or "").strip()
                cm_local_id = str(cm.get("local_id") or "").strip()
                cm_updated = _to_utc_iso(cm.get("updated_at") or cm.get("created_at"))
                cm_deleted = str(cm.get("deleted_at") or "").strip() or None
                cm_is_resp = _is_cm_resp(cm)
                cm_parent_local = str(cm.get("parent_local_id") or "").strip()
                cm_parent_cloud = str(cm.get("parent_moment_id") or "").strip()
                resolved_local_parent = (
                    (cm_parent_local if (cm_parent_local and cm_parent_local in by_id) else None)
                    or (cloud_to_local_moment_id.get(cm_parent_cloud) if cm_parent_cloud else None)
                    or cm_parent_local
                    or cm_parent_cloud
                    or None
                )
                cm_replies = _normalize_coaching_replies(cm.get("coaching_replies")) if "coaching_replies" in cm else None

                idx: int | None = None
                if cm_local_id and cm_local_id in by_id:
                    idx = by_id[cm_local_id]
                elif cm_id and cm_id in by_cloud:
                    idx = by_cloud[cm_id]
                elif cm_id and cm_id in by_id:
                    idx = by_id[cm_id]

                if cm_deleted:
                    if idx is not None:
                        local_ts = _to_utc_iso(cur_anns[idx].get("updated_at") or cur_anns[idx].get("created_at"))
                        if cm_updated >= local_ts:
                            deleted_indices.add(idx)
                            anns_changed = True
                            deleted_moments += 1
                    continue

                if idx is not None:
                    cur = cur_anns[idx]
                    if cm_id:
                        cloud_to_local_moment_id[cm_id] = str(cur.get("id"))
                        if cur.get("cloud_moment_id") != cm_id:
                            cur["cloud_moment_id"] = cm_id
                            by_cloud[cm_id] = idx
                            anns_changed = True
                    # Always merge read-only coaching_replies even if the moment itself wasn't edited
                    if cm_replies is not None:
                        if _replies_fingerprint(cur.get("coaching_replies")) != _replies_fingerprint(cm_replies):
                            cur["coaching_replies"] = cm_replies
                            anns_changed = True
                            updated_replies += 1
                    if cm_is_resp and not cur.get("byoc_response_clip_key") and cm.get("response_clip_key"):
                        cur["byoc_response_clip_key"] = str(cm["response_clip_key"])
                        anns_changed = True
                    if cm_is_resp and not cur.get("byoc_response_overlay_key") and cm.get("response_overlay_key"):
                        cur["byoc_response_overlay_key"] = str(cm["response_overlay_key"])
                        anns_changed = True
                    local_ts = _to_utc_iso(cur.get("updated_at") or cur.get("created_at"))
                    if cm_updated > local_ts:
                        cur["note"] = str(cm.get("note") or "")
                        if isinstance(cm.get("tags"), list):
                            cur["tags"] = [str(t).strip() for t in cm["tags"] if str(t).strip()][:12]
                        if str(cur.get("source") or "") != "takeover_response" and not cm_is_resp:
                            k_in = str(cm.get("kind") or "note").strip().lower()
                            if k_in in VALID_KINDS:
                                cur["kind"] = k_in
                        if cm_is_resp:
                            cur["source"] = "takeover_response"
                            cur["kind"] = "response"
                            if resolved_local_parent and not cur.get("parent_moment_id"):
                                cur["parent_moment_id"] = resolved_local_parent
                            for rk, rv in _extract_response_meta(cm).items():
                                cur[rk] = rv
                        if int(cm.get("start_gf") or 0) > 0 and int(cm.get("end_gf") or 0) > int(cm.get("start_gf") or 0):
                            cur["start_gf"] = int(cm["start_gf"])
                            cur["end_gf"] = int(cm["end_gf"])
                        if int(cm.get("anchor_gf") or 0) > 0:
                            cur["anchor_gf"] = int(cm["anchor_gf"])
                        vis = str(cm.get("visibility") or "private").strip().lower()
                        if vis == "unlisted" and cm.get("share_token"):
                            cur["cloud_visibility"] = "unlisted"
                            cur["cloud_share_token"] = cm.get("share_token")
                            cur["cloud_share_url"] = cm.get("share_url")
                            cur["shared_caption"] = str(cm.get("shared_caption") or "")
                            cur["include_note_on_share"] = bool(cm.get("include_note_on_share", False))
                            cur["hide_player_names"] = bool(cm.get("hide_player_names", False))
                        elif vis == "private":
                            cur["cloud_visibility"] = "private"
                            cur["cloud_share_token"] = None
                            cur["cloud_share_url"] = None
                        cur["updated_at"] = cm_updated
                        anns_changed = True
                        pulled_moments += 1
                    continue

                # Brand-new moment from cloud/mobile -> append locally (preserving private visibility!)
                qid = str(cm.get("quark_id") or "").strip()
                if not qid:
                    continue
                new_local_id = cm_local_id or cm_id
                if not new_local_id:
                    continue
                round_id = max(1, int(cm.get("round_id") or 1))
                persp = 2 if int(cm.get("perspective") or 1) == 2 else 1
                anchor_gf = max(1, int(cm.get("anchor_gf") or cm.get("start_gf") or 1))
                start_gf = max(1, int(cm.get("start_gf") or max(1, anchor_gf - 120)))
                end_gf = max(start_gf + 1, int(cm.get("end_gf") or (start_gf + 90)))
                k_in = "response" if cm_is_resp else str(cm.get("kind") or "note").strip().lower()
                if k_in not in VALID_KINDS:
                    k_in = "note"
                vis = "unlisted" if (str(cm.get("visibility") or "").lower() == "unlisted" and cm.get("share_token")) else "private"
                rec: dict[str, Any] = {
                    "id": new_local_id,
                    "owner": default_owner,
                    "source": "takeover_response" if cm_is_resp else "annotation",
                    "parent_moment_id": resolved_local_parent if cm_is_resp else None,
                    "quark_id": qid,
                    "round_id": round_id,
                    "perspective": persp,
                    "anchor_gf": anchor_gf,
                    "start_gf": start_gf,
                    "end_gf": end_gf,
                    "takeover_gf": max(start_gf + 20, min(end_gf, anchor_gf - 30)) if (anchor_gf - start_gf) >= 50 else (start_gf + 20),
                    "is_range": True,
                    "kind": k_in,
                    "tags": [str(t).strip() for t in (cm.get("tags") or []) if str(t).strip()][:12],
                    "goal_ids": [],
                    "playlist_ids": [],
                    "note": str(cm.get("note") or ""),
                    "queued_drill": False,
                    "drill_status": "none",
                    "drill_error": None,
                    "cloud_moment_id": cm_id or None,
                    "cloud_visibility": vis,
                    "cloud_share_token": cm.get("share_token") if vis == "unlisted" else None,
                    "cloud_share_url": cm.get("share_url") if vis == "unlisted" else None,
                    "shared_caption": str(cm.get("shared_caption") or ""),
                    "include_note_on_share": bool(cm.get("include_note_on_share", False)),
                    "hide_player_names": bool(cm.get("hide_player_names", False)),
                    "coaching_replies": cm_replies if cm_replies is not None else [],
                    "created_at": _to_utc_iso(cm.get("created_at") or cm_updated),
                    "updated_at": cm_updated,
                }
                if cm_is_resp:
                    for rk, rv in _extract_response_meta(cm).items():
                        rec[rk] = rv
                    if cm.get("response_clip_key"):
                        rec["byoc_response_clip_key"] = str(cm["response_clip_key"])
                    if cm.get("response_overlay_key"):
                        rec["byoc_response_overlay_key"] = str(cm["response_overlay_key"])
                new_idx = len(cur_anns)
                cur_anns.append(rec)
                by_id[new_local_id] = new_idx
                if cm_id:
                    by_cloud[cm_id] = new_idx
                    cloud_to_local_moment_id[cm_id] = new_local_id
                anns_changed = True
                pulled_moments += 1
                if cm_replies:
                    updated_replies += 1

            if anns_changed:
                final_anns = [a for i, a in enumerate(cur_anns) if i not in deleted_indices]
                _write_jsonl_atomic(ann_path, final_anns)

            # Merge set_notes
            sn_path = set_notes_jsonl_path(data_root)
            cur_sns = _read_jsonl(sn_path)
            sn_by_qid = {str(s.get("quark_id")): s for s in cur_sns if s.get("quark_id")}
            sn_changed = False
            for sn in in_set_notes:
                if not isinstance(sn, dict):
                    continue
                qid = str(sn.get("quark_id") or "").strip()
                if not qid:
                    continue
                sn_updated = _to_utc_iso(sn.get("updated_at"))
                note_txt = str(sn.get("note") or "")
                tags_list = [str(t).strip() for t in (sn.get("tags") or []) if str(t).strip()][:12]
                cur_sn = sn_by_qid.get(qid)
                if cur_sn is None:
                    if not note_txt and not tags_list:
                        continue
                    sn_by_qid[qid] = {
                        "quark_id": qid,
                        "owner": default_owner,
                        "note": note_txt,
                        "tags": tags_list,
                        "updated_at": sn_updated,
                    }
                    sn_changed = True
                    pulled_set_notes += 1
                else:
                    local_ts = _to_utc_iso(cur_sn.get("updated_at"))
                    if sn_updated > local_ts:
                        cur_sn["note"] = note_txt
                        cur_sn["tags"] = tags_list
                        cur_sn["updated_at"] = sn_updated
                        sn_changed = True
                        pulled_set_notes += 1
            if sn_changed:
                _write_jsonl_atomic(sn_path, list(sn_by_qid.values()))

        # 4. Merge incoming unified playlists & focuses atomically under _PLAYLISTS_LOCK
        with _PLAYLISTS_LOCK:
            pl_path = playlists_jsonl_path(data_root)
            cur_pls = _load_records_unlocked(data_root)
            pl_by_id: dict[str, int] = {str(p.get("id")): i for i, p in enumerate(cur_pls) if p.get("id")}
            pl_deleted_indices: set[int] = set()
            pls_changed = False

            for cpl in in_playlists:
                if not isinstance(cpl, dict):
                    continue
                cpl_id = str(cpl.get("id") or "").strip()
                cpl_local_id = str(cpl.get("local_id") or "").strip()
                cpl_updated = _to_utc_iso(cpl.get("updated_at") or cpl.get("created_at"))
                cpl_deleted = str(cpl.get("deleted_at") or "").strip() or None

                idx: int | None = None
                if cpl_local_id and cpl_local_id in pl_by_id:
                    idx = pl_by_id[cpl_local_id]
                elif cpl_id and cpl_id in pl_by_id:
                    idx = pl_by_id[cpl_id]

                if cpl_deleted:
                    if idx is not None:
                        local_ts = _to_utc_iso(cur_pls[idx].get("updated_at") or cur_pls[idx].get("created_at"))
                        if cpl_updated >= local_ts:
                            pl_deleted_indices.add(idx)
                            pls_changed = True
                            deleted_playlists += 1
                    continue

                is_focus = bool(cpl.get("is_focus", False))
                raw_fs = str(cpl.get("focus_status") or cpl.get("status") or "").strip().lower()
                if is_focus and raw_fs == "archived":
                    is_focus = False
                    focus_status: str | None = None
                elif is_focus:
                    focus_status = "graduated" if raw_fs == "graduated" else "active"
                else:
                    focus_status = None

                mapped_items: list[dict[str, Any]] = []
                for it in cpl.get("items") or []:
                    if not isinstance(it, dict):
                        continue
                    cm_ref = str(it.get("moment_id") or "").strip()
                    mapped_iid = cloud_to_local_moment_id.get(cm_ref) or str(it.get("item_id") or it.get("id") or "").strip()
                    mapped_items.append(
                        {
                            "item_id": mapped_iid,
                            "source": str(it.get("source") or "moment"),
                            "quark_id": str(it.get("quark_id") or ""),
                            "round_id": int(it.get("round_id") or 0),
                            "perspective": 2 if int(it.get("perspective") or 1) == 2 else 1,
                            "start_gf": int(it.get("start_gf") or 0),
                            "end_gf": int(it.get("end_gf") or 0),
                            "anchor_gf": int(it.get("anchor_gf") or 0),
                            "label": str(it.get("label") or ""),
                            "note": str(it.get("note") or ""),
                            "tags": list(it.get("tags") or []),
                            "added_at": str(it.get("added_at") or cpl_updated),
                        }
                    )

                if idx is not None:
                    cur = cur_pls[idx]
                    local_ts = _to_utc_iso(cur.get("updated_at") or cur.get("created_at"))
                    if cpl_updated > local_ts:
                        merged = _normalize_playlist(
                            {
                                "id": cur["id"],
                                "owner": cur.get("owner") or default_owner,
                                "name": cpl.get("name") or cpl.get("title") or cur.get("name"),
                                "description": cpl.get("description") if "description" in cpl else cur.get("description"),
                                "kind": _map_incoming_pl_kind(cpl.get("kind")),
                                "shareable": bool(cpl.get("shareable", cur.get("shareable", False))),
                                "is_focus": is_focus,
                                "focus_status": focus_status,
                                "matchup_char": cpl.get("matchup_char") or "",
                                "tags": cpl.get("tags") or [],
                                "source_insight_id": cpl.get("source_insight_id") or cur.get("source_insight_id"),
                                "trend_hint": cpl.get("trend_hint") or "",
                                "graduated_at": cpl.get("graduated_at") if focus_status == "graduated" else None,
                                "items": mapped_items,
                                "created_at": cur.get("created_at") or cpl_updated,
                                "updated_at": cpl_updated,
                            }
                        )
                        cur_pls[idx] = merged
                        pls_changed = True
                        pulled_playlists += 1
                    continue

                new_pid = cpl_local_id or cpl_id
                if not new_pid:
                    continue
                new_pl = _normalize_playlist(
                    {
                        "id": new_pid,
                        "owner": default_owner,
                        "name": cpl.get("name") or cpl.get("title") or "Untitled",
                        "description": cpl.get("description") or "",
                        "kind": _map_incoming_pl_kind(cpl.get("kind")),
                        "shareable": bool(cpl.get("shareable", False)),
                        "is_focus": is_focus,
                        "focus_status": focus_status,
                        "matchup_char": cpl.get("matchup_char") or "",
                        "tags": cpl.get("tags") or [],
                        "source_insight_id": cpl.get("source_insight_id") or None,
                        "trend_hint": cpl.get("trend_hint") or "",
                        "graduated_at": cpl.get("graduated_at") if focus_status == "graduated" else None,
                        "items": mapped_items,
                        "created_at": _to_utc_iso(cpl.get("created_at") or cpl_updated),
                        "updated_at": cpl_updated,
                    }
                )
                pl_by_id[new_pid] = len(cur_pls)
                cur_pls.append(new_pl)
                pls_changed = True
                pulled_playlists += 1

            if pls_changed:
                final_pls = [p for i, p in enumerate(cur_pls) if i not in pl_deleted_indices]
                _write_jsonl_atomic(pl_path, final_pls)

        # 5. Advance last_sync_at & prune acknowledged tombstones
        with _SYNC_STATE_LOCK:
            fresh_state = _load_sync_state(data_root)
            fresh_state["last_sync_at"] = server_time
            for k in pushed_mom_tomb_keys:
                fresh_state["tombstones"]["moment"].pop(k, None)
            for k in pushed_pl_tomb_keys:
                fresh_state["tombstones"]["playlist"].pop(k, None)
            _save_sync_state(fresh_state, data_root)

        changed = bool(
            pulled_moments
            or deleted_moments
            or pulled_set_notes
            or pulled_playlists
            or deleted_playlists
            or updated_replies
        )
        return {
            "ok": True,
            "changed": changed,
            "server_time": server_time,
            "pulled_moments": pulled_moments,
            "deleted_moments": deleted_moments,
            "pulled_set_notes": pulled_set_notes,
            "pulled_playlists": pulled_playlists,
            "deleted_playlists": deleted_playlists,
            "updated_replies": updated_replies,
            "pushed": {
                "moments": len(push_moments),
                "set_notes": len(push_set_notes),
                "playlists": len(push_playlists),
            },
            "pulled": {
                "moments": pulled_moments,
                "deleted_moments": deleted_moments,
                "set_notes": pulled_set_notes,
                "playlists": pulled_playlists,
                "deleted_playlists": deleted_playlists,
                "updated_replies": updated_replies,
            },
        }
    finally:
        _SYNC_FLIGHT_LOCK.release()


def trigger_ondemand_metadata_sync(
    data_dir: Path = DEFAULT_DATA_DIR,
    *,
    force: bool = False,
    min_interval_s: float = 15.0,
    session: Any | None = None,
    cloud_base_url: str | None = None,
) -> dict[str, Any]:
    """Run metadata sync with a server-side 15s throttle unless `force=True`."""
    data_root = data_dir.resolve()
    key = str(data_root)
    now_mono = time.monotonic()
    with _ONDEMAND_LOCK:
        last = _ONDEMAND_LAST_RUN.get(key, 0.0)
        if not force and last > 0.0 and (now_mono - last) < float(min_interval_s):
            return {
                "ok": True,
                "changed": False,
                "throttled": True,
                "pulled_moments": 0,
                "pulled_set_notes": 0,
                "pulled_playlists": 0,
                "deleted_moments": 0,
                "deleted_playlists": 0,
                "updated_replies": 0,
            }
        _ONDEMAND_LAST_RUN[key] = now_mono

    res = sync_metadata_with_cloud(data_root, session=session, cloud_base_url=cloud_base_url)
    if not res.get("ok"):
        return {
            "ok": False,
            "changed": False,
            "skipped": bool(res.get("skipped", False)),
            "reason": res.get("reason"),
            "error": res.get("error"),
            "pulled_moments": 0,
            "pulled_set_notes": 0,
            "pulled_playlists": 0,
            "deleted_moments": 0,
            "deleted_playlists": 0,
            "updated_replies": 0,
        }
    return {
        "ok": True,
        "changed": bool(res.get("changed", False)),
        "skipped": bool(res.get("skipped", False)),
        "pulled_moments": int(res.get("pulled_moments", 0)),
        "pulled_set_notes": int(res.get("pulled_set_notes", 0)),
        "pulled_playlists": int(res.get("pulled_playlists", 0)),
        "deleted_moments": int(res.get("deleted_moments", 0)),
        "deleted_playlists": int(res.get("deleted_playlists", 0)),
        "updated_replies": int(res.get("updated_replies", 0)),
    }


class MetadataSyncPoller:
    """Lightweight background poller pulling mobile edits & coaching replies to Desktop Companion."""

    def __init__(
        self,
        *,
        data_dir: Path = DEFAULT_DATA_DIR,
        base_interval_s: float = 45.0,
        max_backoff_s: float = 300.0,
        is_live_match_fn: Callable[[], bool] | None = None,
        sync_fn: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        self.data_dir = data_dir.resolve()
        self.base_interval_s = max(1.0, float(base_interval_s))
        self.max_backoff_s = max(self.base_interval_s, float(max_backoff_s))
        self._is_live_match_fn = is_live_match_fn
        self._sync_fn = sync_fn or sync_metadata_with_cloud
        self._stop_evt = threading.Event()
        self._thread: threading.Thread | None = None
        self._current_interval_s = self.base_interval_s

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_evt.clear()
        self._current_interval_s = self.base_interval_s
        self._thread = threading.Thread(target=self._loop, name="fc-meta-sync-poller", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_evt.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)

    def poll_once(self) -> dict[str, Any]:
        if not get_cloud_token(self.data_dir):
            self._current_interval_s = self.base_interval_s
            return {"ok": False, "skipped": True, "reason": "cloud_not_connected"}
        if self._is_live_match_fn is not None:
            try:
                if self._is_live_match_fn():
                    return {"ok": True, "skipped": True, "reason": "in_live_match"}
            except Exception:  # noqa: BLE001
                pass
        try:
            res = self._sync_fn(self.data_dir)
            if res.get("ok"):
                self._current_interval_s = self.base_interval_s
            elif not res.get("skipped"):
                self._current_interval_s = min(self.max_backoff_s, self._current_interval_s * 2.0)
            return res
        except Exception as exc:  # noqa: BLE001
            self._current_interval_s = min(self.max_backoff_s, self._current_interval_s * 2.0)
            return {"ok": False, "error": str(exc)}

    def _loop(self) -> None:
        while not self._stop_evt.wait(self._current_interval_s):
            if self._stop_evt.is_set():
                break
            self.poll_once()


def schedule_metadata_sync(
    data_dir: Path = DEFAULT_DATA_DIR,
    *,
    delay_s: float = 2.5,
) -> bool:
    """Schedule a debounced background metadata sync if the Companion has a paired `cloud_token`."""
    data_root = data_dir.resolve()
    if not get_cloud_token(data_root):
        return False
    key = str(data_root)

    def _run() -> None:
        with _DEBOUNCE_LOCK:
            _DEBOUNCE_TIMERS.pop(key, None)
        try:
            sync_metadata_with_cloud(data_root)
        except Exception:  # noqa: BLE001
            pass

    with _DEBOUNCE_LOCK:
        old = _DEBOUNCE_TIMERS.pop(key, None)
        if old is not None:
            old.cancel()
        t = threading.Timer(max(0.05, float(delay_s)), _run)
        t.daemon = True
        t.name = "fc-meta-sync"
        _DEBOUNCE_TIMERS[key] = t
        t.start()
    return True


def cancel_pending_metadata_sync(data_dir: Path | None = None) -> None:
    """Cancel any queued debounced metadata sync timer (e.g. on server shutdown)."""
    with _DEBOUNCE_LOCK:
        if data_dir is None:
            for t in _DEBOUNCE_TIMERS.values():
                t.cancel()
            _DEBOUNCE_TIMERS.clear()
        else:
            t = _DEBOUNCE_TIMERS.pop(str(data_dir.resolve()), None)
            if t is not None:
                t.cancel()
