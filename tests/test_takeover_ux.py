"""Tests for Replay Takeover UX upgrade:
- sanitize_note() Unicode normalization, newline preservation, 600-char cap, empty-note handling
- encode_env_note() single-line Windows env var encoding
- validate_takeover_payload() explicit note field & generic fallback label filtering
- TakeoverManager.launch() FC_NOTE propagation & bookmark default-note handling
- fightcadelab:// URI note round-trip
- Lua 5.1 structural regression checks for replay_takeover.lua & grouflon_training_bridge.lua
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fightcade_analysis.takeover import (
    TakeoverManager,
    encode_env_note,
    sanitize_note,
    validate_takeover_payload,
)
from fightcade_analysis.uri_scheme import build_takeover_uri, parse_companion_uri

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_sanitize_note_normalizes_unicode_preserves_newlines_and_caps_600() -> None:
    raw = (
        "  \u201cBait throw\u201d \u2192 crouch tech \u2014 don\u2019t press early\u2026 \U0001f525\n"
        "\u2022 Punish whiffed cr.MK \u2013 confirm SA2\r\n"
        "\r\n\r\n\r\n"
        "Watch meter \u2190 backdash corner\u00a0escape \u2194 neutral  "
    )
    cleaned = sanitize_note(raw)
    assert cleaned == (
        '"Bait throw" -> crouch tech - don\'t press early...\n'
        "- Punish whiffed cr.MK - confirm SA2\n\n"
        "Watch meter <- backdash corner escape <-> neutral"
    )
    assert all(ch == "\n" or 32 <= ord(ch) <= 126 for ch in cleaned)

    # Empty, whitespace-only, None, and emoji-only inputs all sanitize to ""
    assert sanitize_note(None) == ""
    assert sanitize_note("") == ""
    assert sanitize_note("   \r\n\t  ") == ""
    assert sanitize_note("\U0001f525\U0001f3af\u2728") == ""

    # 600-char cap enforced cleanly
    long_note = "a" * 595 + " bcdefghijk"
    capped = sanitize_note(long_note)
    assert len(capped) == 600
    assert capped == ("a" * 595 + " bcde")

    # encode_env_note escapes backslashes and newlines cleanly
    encoded = encode_env_note("Line 1\nPath C:\\foo\nLine 3")
    assert encoded == "Line 1\\nPath C:\\\\foo\\nLine 3"
    assert "\n" not in encoded
    assert encode_env_note("") == ""


def test_validate_takeover_payload_note_and_generic_label_filtering() -> None:
    base = {"quark_id": "1795499797641-7540", "frame": 14174, "player": 1}

    # Explicit multiline note preserved with Unicode normalized
    req1 = validate_takeover_payload(
        {
            **base,
            "label": "Mistake",
            "note": "Block high\u2014then punish\n- Watch jump-in",
        }
    )
    assert req1["label"] == "Mistake"
    assert req1["note"] == "Block high-then punish\n- Watch jump-in"

    # Explicit empty note does NOT fall back to label
    req2 = validate_takeover_payload({**base, "label": "Anti-air with cr.HP", "note": ""})
    assert req2["note"] == ""

    # Legacy caller omitting `note` falls back to real descriptive label
    req3 = validate_takeover_payload({**base, "label": "Anti-air with cr.HP"})
    assert req3["note"] == "Anti-air with cr.HP"

    # Legacy caller omitting `note` with generic fallback label yields ""
    for generic in (
        "Mistake",
        "Question",
        "Good Play",
        "Opp Habit",
        "Note",
        "Moment",
        "Select Mark",
        "Manual Selection gf19525..gf19898",
        "In-game Select mark #2 (R1)",
        "",
    ):
        req_g = validate_takeover_payload({**base, "label": generic})
        assert req_g["note"] == "", f"Generic label {generic!r} should not become coaching note"


def test_takeover_manager_passes_fc_note_and_filters_default_bookmark_notes(tmp_path: Path) -> None:
    sav_dir = tmp_path / "savestates"
    sel_dir = tmp_path / "selections"
    sav_dir.mkdir()
    sel_dir.mkdir()

    fs_path = sav_dir / "1795499797641-7540_gf14174.fs"
    inp_path = sav_dir / "1795499797641-7540_gf14174.inputs"
    fs_path.write_bytes(b"fakefs")
    inp_path.write_text("game_frame,p1_mask,p2_mask\n14100,0,0\n", encoding="utf-8")

    sel_fs = sel_dir / "sel_1.fs"
    sel_inp = sel_dir / "sel_1.inputs"
    sel_fs.write_bytes(b"fakefs")
    sel_inp.write_text("game_frame,p1_mask,p2_mask\n19525,0,0\n", encoding="utf-8")

    (sel_dir / "queue.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "sel_default",
                        "quark_id": "1795499797641-7540",
                        "start_gf": 19525,
                        "end_gf": 19898,
                        "perspective": 1,
                        "savestate": str(sel_fs),
                        "inputs": str(sel_inp),
                        "note": "In-game Select mark #1 (R1)",
                    }
                ),
                json.dumps(
                    {
                        "id": "sel_real",
                        "quark_id": "1795499797641-7540",
                        "start_gf": 19525,
                        "end_gf": 19898,
                        "perspective": 1,
                        "savestate": str(sel_fs),
                        "inputs": str(sel_inp),
                        "note": "Parry low\u2192punish\nSecond line",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    fake_exe = tmp_path / "fcadefbneo_fast.exe"
    fake_exe.write_bytes(b"MZ")
    fake_lua = tmp_path / "replay_takeover.lua"
    fake_lua.write_text("-- lua", encoding="utf-8")

    spawned: list[dict[str, Any]] = []

    class FakeProc:
        pid = 5555

        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    def fake_popen(cmd: str, **kwargs):
        spawned.append({"cmd": cmd, "env": kwargs["env"]})
        return FakeProc()

    mgr = TakeoverManager(
        data_dir=tmp_path,
        fbneo_exe=fake_exe,
        replay_takeover_lua=fake_lua,
        seek_lua=fake_lua,
        popen_fn=fake_popen,
    )

    # 1. Explicit multiline note encoded into FC_NOTE + FC_TRAINING_SETTINGS always set even without Grouflon
    res1 = mgr.launch(
        {
            "quark_id": "1795499797641-7540",
            "frame": 14174,
            "player": 1,
            "label": "Mistake",
            "note": "Line 1\nLine 2 \u2014 cr.HP",
        }
    )
    assert res1["note"] == "Line 1\nLine 2 - cr.HP"
    assert spawned[-1]["env"]["FC_NOTE"] == "Line 1\\nLine 2 - cr.HP"
    assert spawned[-1]["env"]["FC_TRAINING_SETTINGS"] == str((sel_dir / "takeover_training.cfg").resolve())

    # 2. Default Select mark note is NOT treated as a coaching note
    res2 = mgr.launch({"selection_id": "sel_default"})
    assert res2["note"] == ""
    assert spawned[-1]["env"]["FC_NOTE"] == ""

    # 3. Annotated Select mark bookmark propagates its full note
    res3 = mgr.launch({"selection_id": "sel_real"})
    assert res3["note"] == "Parry low->punish\nSecond line"
    assert spawned[-1]["env"]["FC_NOTE"] == "Parry low->punish\\nSecond line"

    # 4. Explicit empty note overrides bookmark note
    res4 = mgr.launch({"selection_id": "sel_real", "note": ""})
    assert res4["note"] == ""
    assert spawned[-1]["env"]["FC_NOTE"] == ""


def test_uri_scheme_takeover_note_round_trip() -> None:
    uri = build_takeover_uri(
        quark_id="1728857242828-5771",
        frame=19501,
        player=2,
        label="Mistake",
        note="Parry cr.MK\nPunish SA2 \u2014 corner carry",
    )
    assert len(uri) <= 2048
    parsed = parse_companion_uri(uri)
    assert parsed["action"] == "takeover"
    assert parsed["payload"]["note"] == "Parry cr.MK\nPunish SA2 - corner carry"


def test_lua_takeover_and_bridge_structural_invariants() -> None:
    takeover_lua = (REPO_ROOT / "lua" / "replay_takeover.lua").read_text(encoding="utf-8")
    bridge_lua = (REPO_ROOT / "lua" / "grouflon_training_bridge.lua").read_text(encoding="utf-8")

    # Dot countdown and persistent bottom LABEL strip removed
    assert "draw_dot" not in takeover_lua
    assert 'elseif LABEL ~= ""' not in takeover_lua

    # New UX + CPS-3 sprite-scramble fix present
    assert "FC_NOTE" in takeover_lua
    assert "freeze_settle_frames" in takeover_lua
    assert "Full note in Start > Notes" in takeover_lua
    assert 'STARTING IN %.2fs' in takeover_lua
    assert "get_drill_note" in takeover_lua

    # Dedicated Notes tab in Grouflon training bridge
    assert 'name = "Notes"' in bridge_lua
    assert "No note attached to this drill." in bridge_lua
    assert "_notes_scroll" in bridge_lua

    # Standalone Native Lua Start Menu (works without Grouflon)
    assert "load_native_settings" in takeover_lua
    assert "save_native_settings" in takeover_lua
    assert "draw_native_menu" in takeover_lua
    assert "build_native_menu_items" in takeover_lua
    assert "apply_native_menu_item" in takeover_lua
    assert "Save Attempt to Lab" in takeover_lua
    assert "Save Prior Attempt" in takeover_lua
    assert "P2 Start" in takeover_lua
    assert "Start: Menu" in takeover_lua
    # Lua 5.1 safety & zero em dashes in executable/HUD strings
    code_lines = [ln for ln in takeover_lua.splitlines() if not ln.lstrip().startswith("--")]
    code_only = "\n".join(code_lines)
    assert "\u2014" not in code_only
    assert " // " not in code_only
    assert " << " not in code_only
    assert " >> " not in code_only


def test_config_inheritance_syncs_ui_overlay_assets_for_private_bin(tmp_path: Path) -> None:
    from fightcade_analysis.env_config import ensure_fbneo_config_inheritance

    stock_dir = tmp_path / "Fightcade" / "emulator" / "fbneo"
    (stock_dir / "config" / "games").mkdir(parents=True)
    (stock_dir / "ui" / "shaders").mkdir(parents=True)
    (stock_dir / "ui" / "flags").mkdir(parents=True)
    (stock_dir / "config" / "fcadefbneo.ini").write_text("nVidSelect 4\nszAppRomPaths[0] ROMs\\\n", encoding="utf-8")
    (stock_dir / "config" / "games" / "sfiii3nr1.ini").write_text("input P1\n", encoding="utf-8")
    (stock_dir / "ggponet.dll").write_bytes(b"DLL")
    (stock_dir / "ui" / "font.fnt").write_text("info face=\"Arial\"\n", encoding="utf-8")
    (stock_dir / "ui" / "font_0.png").write_bytes(b"PNG_FONT")
    (stock_dir / "ui" / "scanlines.png").write_bytes(b"PNG_SCAN")
    (stock_dir / "ui" / "shaders" / "crt_standard.fx").write_text("// shader\n", encoding="utf-8")
    (stock_dir / "ui" / "flags" / "us.png").write_bytes(b"FLAG")

    private_bin = tmp_path / "FightcadeLab" / "bin"
    private_bin.mkdir(parents=True)
    fast_exe = private_bin / "fcadefbneo_fast.exe"
    fast_exe.write_bytes(b"MZ")

    res = ensure_fbneo_config_inheritance(fast_exe, stock_fbneo_dir=stock_dir, data_dir=tmp_path / "data")
    assert res["same_dir"] is False
    assert res["inherited_app_ini"] is True
    assert res["inherited_game_ini"] is True
    assert "ggponet.dll" in res["synced_dlls"]
    assert "font.fnt" in res["synced_ui_files"]
    assert "font_0.png" in res["synced_ui_files"]
    assert "scanlines.png" in res["synced_ui_files"]
    assert "shaders/crt_standard.fx" in res["synced_ui_files"]
    assert not any(p.startswith("flags/") for p in res["synced_ui_files"])
    assert (private_bin / "ui" / "font.fnt").is_file()
    assert (private_bin / "ui" / "font_0.png").is_file()
    assert (private_bin / "ui" / "scanlines.png").is_file()
    assert (private_bin / "ui" / "shaders" / "crt_standard.fx").is_file()
    assert not (private_bin / "ui" / "flags" / "us.png").exists()
    assert (private_bin / "savestates").is_dir()
    assert (private_bin / "fightcade").is_dir()


def _seed_midstream_round_artifacts(
    data_dir: Path,
    qid: str,
    *,
    round_id: int = 1,
    snap_gf: int = 15597,
    ov_start_gf: int = 15597,
    frame_count: int = 240,
) -> tuple[Path, Path, list[tuple[int, int, int]]]:
    rc_dir = data_dir / "replay_cache" / qid
    rc_dir.mkdir(parents=True, exist_ok=True)
    fs_path = rc_dir / f"r{round_id:02d}_gf{snap_gf}.fs"
    fs_path.write_bytes(b"FS" * 60_000)  # > 100 KB valid savestate size

    replays_dir = data_dir / "replays" / qid
    replays_dir.mkdir(parents=True, exist_ok=True)
    rows: list[tuple[int, int, int]] = []
    frames: list[list[object]] = []
    for i in range(frame_count):
        gf = ov_start_gf + i
        m1 = (i * 7 + 3) & 0x3FF
        m2 = (i * 11 + 5) & 0x3FF
        rows.append((gf, m1, m2))
        frames.append([m1, m2, [], [], []])

    ov_path = replays_dir / f"r{round_id:02d}_overlay.json"
    ov_path.write_text(
        json.dumps(
            {
                "v": 1,
                "w": 384,
                "h": 224,
                "start_gf": ov_start_gf,
                "frame_count": frame_count,
                "frames": frames,
            }
        ),
        encoding="utf-8",
    )
    return fs_path, ov_path, rows


def test_overlay_json_input_mask_parity_and_midstream_fallback_without_parquet(tmp_path: Path) -> None:
    import pandas as pd

    from fightcade_analysis.clip_renderer import export_takeover_inputs, find_cached_round_savestate

    # Verify Lua producer passes identical p1.input_mask / p2.input_mask to both telemetry CSV and overlay TSV
    dump_lua = (Path(__file__).resolve().parents[1] / "lua" / "dump_telemetry.lua").read_text(encoding="utf-8")
    assert "p1.input_mask, p2.input_mask" in dump_lua
    assert "overlay.serialize_frame_tsv, gf, p1.input_mask, p2.input_mask" in dump_lua

    qid = "1795572328477-9001"
    fs_path, ov_path, rows = _seed_midstream_round_artifacts(tmp_path, qid, round_id=1, snap_gf=15597, ov_start_gf=15597, frame_count=200)
    # Also seed a malformed in-flight r02_overlay.json to ensure parser skips it gracefully
    (tmp_path / "replays" / qid / "r02_overlay.json").write_text("{truncated json...", encoding="utf-8")

    # 1. With NO .parquet on disk, find_cached_round_savestate matches r01_gf15597.fs + r01_overlay.json
    rc = find_cached_round_savestate(qid, 15650, data_dir=tmp_path)
    assert rc is not None
    found_fs, found_snap, found_src = rc
    assert found_fs == fs_path
    assert found_snap == 15597
    assert found_src == ov_path

    # 2. Export inputs from overlay JSON (both via explicit source_path and via fallback scan with parquet_path=None)
    ov_csv_explicit = tmp_path / "out_ov_explicit.inputs"
    ov_csv_scan = tmp_path / "out_ov_scan.inputs"
    assert export_takeover_inputs(qid, 15650, ov_csv_explicit, data_dir=tmp_path, parquet_path=ov_path, pre_frames=30, post_frames=60) == ov_csv_explicit
    assert export_takeover_inputs(qid, 15650, ov_csv_scan, data_dir=tmp_path, pre_frames=30, post_frames=60) == ov_csv_scan
    assert ov_csv_explicit.read_text(encoding="utf-8") == ov_csv_scan.read_text(encoding="utf-8")

    # 3. Write identical rows to Parquet and confirm byte-for-byte identical CSV output!
    pq_dir = tmp_path / "personal"
    pq_dir.mkdir(parents=True, exist_ok=True)
    pq_path = pq_dir / f"{qid}.parquet"
    pd.DataFrame(
        {
            "game_frame": [r[0] for r in rows],
            "round_id": [1] * len(rows),
            "p1_input_mask": [r[1] for r in rows],
            "p2_input_mask": [r[2] for r in rows],
        }
    ).to_parquet(pq_path, index=False)

    pq_csv = tmp_path / "out_pq.inputs"
    assert export_takeover_inputs(qid, 15650, pq_csv, data_dir=tmp_path, parquet_path=pq_path, pre_frames=30, post_frames=60) == pq_csv
    assert ov_csv_explicit.read_text(encoding="utf-8") == pq_csv.read_text(encoding="utf-8")


def test_round_start_snap_gf_clamp_hits_fast_copy_without_parquet_or_fbneo(tmp_path: Path) -> None:
    from fightcade_analysis.clip_renderer import find_cached_round_savestate
    from fightcade_analysis.round_renderer import bake_drill_savestate

    qid = "1795572328477-9002"
    # Savestate snapped 3 frames AFTER overlay start_gf (common round-start boundary offset!)
    fs_path, ov_path, _ = _seed_midstream_round_artifacts(tmp_path, qid, round_id=1, snap_gf=15600, ov_start_gf=15597, frame_count=200)

    # Requesting start_gf=15597 (3 frames before snap_gf=15600) MUST still resolve & hit <5ms round_cache_copy!
    rc = find_cached_round_savestate(qid, 15597, data_dir=tmp_path)
    assert rc == (fs_path, 15600, ov_path)

    baked = bake_drill_savestate(
        qid,
        start_gf=15597,
        end_gf=15720,
        selection_id="adhoc_clamp_test",
        data_dir=tmp_path,
    )
    assert baked["method"] == "round_cache_copy"
    out_fs = Path(baked["savestate"])
    out_inp = Path(baked["inputs"])
    assert out_fs.is_file() and out_fs.read_bytes() == fs_path.read_bytes()
    assert out_inp.is_file()
    inp_lines = out_inp.read_text(encoding="utf-8").splitlines()
    assert inp_lines[0] == "game_frame,p1_mask,p2_mask"
    assert len(inp_lines) > 100


def test_takeover_manager_launches_instant_savestate_midstream_without_parquet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fightcade_analysis.takeover import TakeoverManager

    qid = "1795572328477-9003"
    _seed_midstream_round_artifacts(tmp_path, qid, round_id=1, snap_gf=15600, ov_start_gf=15598, frame_count=240)

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    fake_exe = bin_dir / "fcadefbneo_fast.exe"
    fake_exe.write_bytes(b"MZ")
    replay_lua = tmp_path / "replay_takeover.lua"
    replay_lua.write_text("-- replay takeover stub", encoding="utf-8")
    seek_lua = tmp_path / "seek_and_takeover.lua"
    seek_lua.write_text("-- seek stub", encoding="utf-8")

    monkeypatch.setattr("fightcade_analysis.takeover.resolve_takeover_fbneo_exe", lambda _p: fake_exe)
    monkeypatch.setattr("fightcade_analysis.takeover.ensure_fbneo_config_inheritance", lambda *a, **kw: None)

    launched: list[dict[str, object]] = []

    class _FakeProc:
        pid = 54321

        def poll(self) -> int | None:
            return None

        def wait(self, timeout: float | None = None) -> int:
            return 0

        def terminate(self) -> None:
            pass

        def kill(self) -> None:
            pass

    def _fake_popen(cmd: str, **kw: object) -> _FakeProc:
        launched.append({"cmd": cmd, "env": kw.get("env")})
        return _FakeProc()

    mgr = TakeoverManager(
        data_dir=tmp_path,
        fbneo_exe=fake_exe,
        replay_takeover_lua=replay_lua,
        seek_lua=seek_lua,
        popen_fn=_fake_popen,
    )
    # Moment clamped to round start (start_gf=15598, 2f before snap_gf=15600) with NO .parquet on disk!
    res = mgr.launch(
        {
            "quark_id": qid,
            "frame": 15640,
            "start_gf": 15598,
            "end_gf": 15740,
            "bake_if_missing": True,
            "player": 1,
        }
    )
    assert res["ok"] is True
    assert res["method"] == "instant_savestate"
    assert res["baked_ad_hoc"] is True
    assert len(launched) == 1
    assert "replay_takeover.lua" in str(launched[0]["cmd"])
    assert "seek_and_takeover.lua" not in str(launched[0]["cmd"])
    env = launched[0]["env"]
    assert isinstance(env, dict)
    assert Path(env["FC_INPUTS_PATH"]).is_file()
    assert Path(env["FC_SAVESTATE_PATH"]).is_file()
