"""Tests for unified `fightcade_username`/`username` config handling and single-pass manifest metadata patching."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

from fightcade_analysis.asset_installer import get_onboarding_status, update_onboarding_state
from fightcade_analysis.match_catalog import (
    ProcessingQueue,
    _has_configured_username,
    _patch_manifest_player_metadata,
    detect_default_username,
    list_matches,
    save_default_username,
)


def _write_fake_ready_match(data_dir: Path, qid: str, p1_name: str = "P1", p2_name: str = "P2") -> Path:
    rep_dir = data_dir / "replays" / qid
    rep_dir.mkdir(parents=True, exist_ok=True)
    # Must be > 1024 bytes for ProcessingQueue single-pass completeness check
    (rep_dir / "r01.mp4").write_bytes(b"\x00\x00\x00\x18ftypisom" + (b"\x00" * 2048))
    mf_path = rep_dir / "manifest.json"
    mf_doc = {
        "version": 3,
        "quark_id": qid,
        "perspective": 1,
        "in_progress": False,
        "p1": {"side": 1, "name": p1_name, "rank_letter": "", "char_id": 4, "char_name": "Ken", "chars": ["Ken"]},
        "p2": {"side": 2, "name": p2_name, "rank_letter": "", "char_id": 14, "char_name": "Akuma", "chars": ["Akuma"]},
        "p1_char": 4,
        "p2_char": 14,
        "p1_char_name": "Ken",
        "p2_char_name": "Akuma",
        "p1_chars": ["Ken"],
        "p2_chars": ["Akuma"],
        "round_count": 1,
        "total_duration_s": 32.5,
        "rounds": [
            {
                "round_id": 1,
                "filename": "r01.mp4",
                "start_gf": 100,
                "end_gf": 2050,
                "frame_count": 1950,
                "fps": 60,
                "duration_s": 32.5,
                "p1_char": 4,
                "p2_char": 14,
                "p1_char_name": "Ken",
                "p2_char_name": "Akuma",
                "winner": 1,
                "hp_curve": [[0, 160, 160], [1950, 80, 0]],
                "markers": [],
            }
        ],
    }
    mf_path.write_text(json.dumps(mf_doc, indent=2), encoding="utf-8")
    return mf_path


def test_config_prefers_fightcade_username_and_surfaces_placeholder_sets(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps({"username": "old_user", "fightcade_username": "new_user"}),
        encoding="utf-8",
    )

    assert _has_configured_username(tmp_path) is True
    assert detect_default_username(tmp_path) == "new_user"
    assert get_onboarding_status(tmp_path)["username"] == "new_user"

    # Legacy config with only `username` still works cleanly in onboarding status too
    cfg_path.write_text(json.dumps({"username": "legacy_only"}), encoding="utf-8")
    assert detect_default_username(tmp_path) == "legacy_only"
    assert get_onboarding_status(tmp_path)["username"] == "legacy_only"

    # Restore mismatched config and verify list_matches(username="new_user") surfaces placeholder-named sets
    cfg_path.write_text(
        json.dumps({"username": "old_user", "fightcade_username": "new_user"}),
        encoding="utf-8",
    )
    qid = "1795590000001-1234"
    _write_fake_ready_match(tmp_path, qid, p1_name="P1", p2_name="P2")

    listing = list_matches(username="new_user", data_dir=tmp_path)
    qids = [m["quark_id"] for m in listing["matches"]]
    assert qid in qids


def test_onboarding_and_save_default_username_keep_both_keys_in_sync(tmp_path: Path) -> None:
    st = update_onboarding_state({"username": "Blankas_Balls"}, data_dir=tmp_path)
    assert st["username"] == "Blankas_Balls"
    cfg1 = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert cfg1["fightcade_username"] == "Blankas_Balls"
    assert cfg1["username"] == "Blankas_Balls"
    assert detect_default_username(tmp_path) == "Blankas_Balls"

    save_default_username("OtherUser", data_dir=tmp_path)
    cfg2 = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert cfg2["fightcade_username"] == "OtherUser"
    assert cfg2["username"] == "OtherUser"
    assert detect_default_username(tmp_path) == "OtherUser"
    assert get_onboarding_status(tmp_path)["username"] == "OtherUser"


def test_processing_queue_single_pass_patches_manifest_before_byoc_sync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Seed config with conflicting legacy `username` vs active `fightcade_username`
    (tmp_path / "config.json").write_text(
        json.dumps({"username": "stale_handle", "fightcade_username": "Blankas_Balls"}),
        encoding="utf-8",
    )

    qid = "1795590000002-5678"
    mf_path = _write_fake_ready_match(tmp_path, qid, p1_name="P1", p2_name="P2")

    # Seed existing parquet + round cache so Step 1 stream is skipped and single-pass fast-path triggers
    pq_dir = tmp_path / "personal"
    pq_dir.mkdir(parents=True, exist_ok=True)
    (pq_dir / f"{qid}.parquet").write_bytes(b"PAR1stub")
    rc_dir = tmp_path / "replay_cache" / qid
    rc_dir.mkdir(parents=True, exist_ok=True)
    (rc_dir / "r01_gf100.fs").write_bytes(b"FS" * 16)

    refresh_calls: list[dict[str, Any]] = []
    manifest_seen_by_byoc: list[dict[str, Any]] = []
    catalog_push_calls: list[str] = []

    def _fake_refresh(username: str, **kwargs: Any) -> dict[str, Any]:
        refresh_calls.append({"username": username, **kwargs})
        # Write fetched Fightcade summary into match_history_<username>.json
        hist_path = tmp_path / f"match_history_{username}.json"
        hist_path.write_text(
            json.dumps(
                {
                    "username": username,
                    "summaries": [
                        {
                            "quarkid": qid,
                            "date": 1795590000002,
                            "duration": 180,
                            "ranked": True,
                            "p1_name": "Blankas_Balls",
                            "p1_rank": 5,
                            "p1_score": 2,
                            "p2_name": "RivalPlayer",
                            "p2_rank": 4,
                            "p2_score": 1,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        return {"ok": True, "username": username, "fetched": 1, "added": 1, "total": 1}

    monkeypatch.setattr("fightcade_analysis.match_catalog.refresh_match_history", _fake_refresh)

    q = ProcessingQueue(
        data_dir=tmp_path,
        scan_fn=lambda *a, **kw: {"ok": True},
        render_fn=lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Single-pass fast-path should skip render_fn")),
        is_live_match_fn=lambda: False,
        stream_cooldown_range=(0.0, 0.0),
    )

    def _fake_byoc_sync(sync_qid: str) -> None:
        assert sync_qid == qid
        # Read manifest.json straight from disk at the moment BYOC sync is triggered!
        manifest_seen_by_byoc.append(json.loads(mf_path.read_text(encoding="utf-8")))

    def _fake_catalog_push(uname: str) -> None:
        catalog_push_calls.append(uname)

    monkeypatch.setattr(q, "_trigger_byoc_auto_sync", _fake_byoc_sync)
    monkeypatch.setattr(q, "_trigger_catalog_snapshot_push", _fake_catalog_push)

    q.enqueue(qid, perspective=1, source="live_watcher")
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        st = q.jobs_by_quark().get(qid, {}).get("state")
        if st in ("done", "error"):
            break
        time.sleep(0.05)
    q.stop()

    final_job = q.jobs_by_quark()[qid]
    assert final_job["state"] == "done", final_job

    # 1. Refresh used `fightcade_username` ("Blankas_Balls"), NOT legacy `username`, with 10s cooldown
    assert len(refresh_calls) == 1
    assert refresh_calls[0]["username"] == "Blankas_Balls"
    assert refresh_calls[0]["cooldown_seconds"] == 10.0

    # 2. Manifest on disk was patched BEFORE _trigger_byoc_auto_sync ran!
    assert len(manifest_seen_by_byoc) == 1
    patched = manifest_seen_by_byoc[0]
    assert patched["p1"]["name"] == "Blankas_Balls"
    assert patched["p2"]["name"] == "RivalPlayer"
    assert patched["p1"]["rank_letter"] == "A"
    assert patched["p2"]["rank_letter"] == "B"
    assert patched["p1_score"] == 2
    assert patched["p2_score"] == 1
    assert patched["ranked"] is True
    assert patched["date"] == 1795590000002
    # Rounds & characters preserved untouched
    assert len(patched["rounds"]) == 1
    assert patched["p1"]["char_name"] == "Ken"
    assert patched["p2"]["char_name"] == "Akuma"

    # 3. Live-watched match also triggered default catalog snapshot push for mobile
    assert catalog_push_calls == ["Blankas_Balls"]


def test_patch_manifest_player_metadata_does_not_overwrite_real_names(tmp_path: Path) -> None:
    qid = "1795590000003-9999"
    mf_path = _write_fake_ready_match(tmp_path, qid, p1_name="RealP1", p2_name="RealP2")
    doc = json.loads(mf_path.read_text(encoding="utf-8"))
    changed = _patch_manifest_player_metadata(
        mf_path,
        doc,
        {"p1_name": "SomeoneElse", "p2_name": "Other"},
    )
    assert changed is False
    assert doc["p1"]["name"] == "RealP1"
    assert doc["p2"]["name"] == "RealP2"
