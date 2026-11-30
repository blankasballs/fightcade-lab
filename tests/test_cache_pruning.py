"""Unit tests for GB-only local replay cache pruning & ProcessingQueue integration."""

from __future__ import annotations

import json
import os
from pathlib import Path
import time
from typing import Any

import fightcade_analysis.match_catalog as mc
from fightcade_analysis.annotations import upsert_set_note
from fightcade_analysis.match_catalog import ProcessingQueue
from fightcade_analysis.round_renderer import prune_old_mobile_replays


def _make_replay_dir(data_dir: Path, qid: str, *, size_bytes: int, mtime: float) -> Path:
    d = data_dir / "replays" / qid
    d.mkdir(parents=True, exist_ok=True)
    mf = d / "manifest.json"
    mf.write_text(
        json.dumps(
            {
                "version": 3,
                "quark_id": qid,
                "perspective": 1,
                "in_progress": False,
                "round_count": 1,
                "rounds": [{"round_id": 1, "filename": "r01.mp4"}],
            }
        ),
        encoding="utf-8",
    )
    payload_bytes = max(0, size_bytes - mf.stat().st_size)
    (d / "r01.mp4").write_bytes(b"\x00" * payload_bytes)
    os.utime(mf, (mtime, mtime))
    os.utime(d, (mtime, mtime))
    return d


def test_no_hidden_30_set_eviction_under_gb_cap(tmp_path: Path) -> None:
    """35 small replay folders well below the default 5 GB cap must NEVER be evicted."""
    base_t = 1_700_000_000.0
    for i in range(35):
        _make_replay_dir(tmp_path, f"179599900{i:04d}-1000", size_bytes=8_192, mtime=base_t + i)

    removed = prune_old_mobile_replays(tmp_path)
    assert removed == []
    remaining = sorted(p.name for p in (tmp_path / "replays").iterdir() if p.is_dir())
    assert len(remaining) == 35


def test_byte_cap_evicts_oldest_unprotected_while_keeping_protected(tmp_path: Path) -> None:
    """When total bytes exceed max_cache_bytes, oldest unprotected sets are pruned while protected stay intact."""
    base_t = 1_700_000_000.0
    _make_replay_dir(tmp_path, "1795999000001-1111", size_bytes=10_000, mtime=base_t + 1)  # protected oldest
    _make_replay_dir(tmp_path, "1795999000002-2222", size_bytes=10_000, mtime=base_t + 2)  # unprotected oldest
    _make_replay_dir(tmp_path, "1795999000003-3333", size_bytes=10_000, mtime=base_t + 3)  # unprotected mid
    _make_replay_dir(tmp_path, "1795999000004-4444", size_bytes=10_000, mtime=base_t + 4)  # unprotected newest

    upsert_set_note("1795999000001-1111", note="Protected set takeaway", data_dir=tmp_path)

    removed = prune_old_mobile_replays(tmp_path, max_cache_bytes=22_000)
    assert removed == ["1795999000002-2222", "1795999000003-3333"]
    assert (tmp_path / "replays" / "1795999000001-1111").is_dir()
    assert (tmp_path / "replays" / "1795999000004-4444").is_dir()


def test_protected_sets_do_not_starve_explicit_max_sets(tmp_path: Path) -> None:
    """Explicit max_sets counts only unprotected sets so protected sets never starve unprotected ones to 0."""
    base_t = 1_700_000_000.0
    prot_ids = ["1795999100001-1111", "1795999100002-2222", "1795999100003-3333"]
    unprot_ids = ["1795999100004-4444", "1795999100005-5555"]
    for idx, qid in enumerate(prot_ids):
        _make_replay_dir(tmp_path, qid, size_bytes=4_096, mtime=base_t + idx)
        upsert_set_note(qid, note=f"Protected note {idx}", data_dir=tmp_path)
    for idx, qid in enumerate(unprot_ids, start=10):
        _make_replay_dir(tmp_path, qid, size_bytes=4_096, mtime=base_t + idx)

    removed = prune_old_mobile_replays(tmp_path, max_sets=2, max_cache_bytes=0)
    assert removed == []
    for qid in prot_ids + unprot_ids:
        assert (tmp_path / "replays" / qid).is_dir()


def test_exclude_quark_ids_protects_just_rendered_even_when_protected_exceeds_cap(tmp_path: Path) -> None:
    """Even if protected sets alone exceed max_cache_bytes, exclude_quark_ids is NEVER pruned."""
    base_t = 1_700_000_000.0
    _make_replay_dir(tmp_path, "1795999200001-1111", size_bytes=20_000, mtime=base_t + 1)
    _make_replay_dir(tmp_path, "1795999200002-2222", size_bytes=20_000, mtime=base_t + 2)
    _make_replay_dir(tmp_path, "1795999200003-3333", size_bytes=10_000, mtime=base_t + 3)  # older unprotected
    _make_replay_dir(tmp_path, "q_just_rendered", size_bytes=10_000, mtime=base_t + 4)

    upsert_set_note("1795999200001-1111", note="Protected 1", data_dir=tmp_path)
    upsert_set_note("1795999200002-2222", note="Protected 2", data_dir=tmp_path)

    # Protected sets alone total 40,000 bytes > max_cache_bytes=25,000
    removed = prune_old_mobile_replays(
        tmp_path,
        max_cache_bytes=25_000,
        exclude_quark_ids={"q_just_rendered"},
    )
    assert removed == ["1795999200003-3333"]
    assert (tmp_path / "replays" / "q_just_rendered").is_dir()
    assert (tmp_path / "replays" / "1795999200001-1111").is_dir()
    assert (tmp_path / "replays" / "1795999200002-2222").is_dir()


def test_processing_queue_default_invokes_byte_cap_prune_with_qid_excluded(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    """ProcessingQueue defaults to max_mobile_sets=0 and calls prune_old_mobile_replays(..., max_sets=0, exclude_quark_ids={qid})
    on both single-pass and offline render completion paths."""
    calls: list[dict[str, Any]] = []

    def spy_prune(
        data_dir: Path,
        *,
        max_sets: int = 0,
        max_cache_bytes: int | None = None,
        exclude_quark_ids: set[str] | frozenset[str] | None = None,
    ) -> list[str]:
        calls.append(
            {
                "data_dir": data_dir,
                "max_sets": max_sets,
                "max_cache_bytes": max_cache_bytes,
                "exclude_quark_ids": set(exclude_quark_ids or ()),
            }
        )
        return []

    monkeypatch.setattr(mc, "prune_old_mobile_replays", spy_prune)

    # Set up both jobs: q1 hits single_pass_mf path, q2 hits offline _render_fn path
    q1 = "1795999300001-1111"
    q2 = "1795999300002-2222"
    _make_replay_dir(tmp_path, q1, size_bytes=4_096, mtime=1_700_000_001.0)
    pers_dir = tmp_path / "personal"
    pers_dir.mkdir(parents=True, exist_ok=True)
    for q in (q1, q2):
        (pers_dir / f"{q}.parquet").write_bytes(b"PAR1")
        cdir = tmp_path / "replay_cache" / q
        cdir.mkdir(parents=True, exist_ok=True)
        (cdir / "r01_gf1000.fs").write_bytes(b"FS")

    pq = ProcessingQueue(
        data_dir=tmp_path,
        scan_fn=lambda *a, **k: None,
        render_fn=lambda qid, **k: {"round_count": 1},
        is_live_match_fn=lambda: False,
        stream_cooldown_s=0.0,
        delayed_meta_retry_s=0.0,
    )
    assert pq.max_mobile_sets == 0
    monkeypatch.setattr(pq, "_trigger_byoc_auto_sync", lambda q: None)
    monkeypatch.setattr(pq, "_trigger_catalog_snapshot_push", lambda u: None)

    try:
        pq.enqueue(q1, perspective=1, source="manual")
        pq.enqueue(q2, perspective=1, source="manual")

        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and len(calls) < 2:
            time.sleep(0.02)

        assert len(calls) == 2
        assert calls[0]["max_sets"] == 0
        assert calls[0]["exclude_quark_ids"] == {q1}
        assert calls[1]["max_sets"] == 0
        assert calls[1]["exclude_quark_ids"] == {q2}
    finally:
        pq.stop()
