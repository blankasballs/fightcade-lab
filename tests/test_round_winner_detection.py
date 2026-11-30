"""Tests for authoritative CPS-3 RAM round-outcome detection (KO flags, rounds_won, Time Over, and legacy fallback)."""

from __future__ import annotations

from pathlib import Path
import re

import pandas as pd
import pytest

from fightcade_analysis.csv_to_parquet import SCHEMA_DTYPES, convert_csv_to_parquet
from fightcade_analysis.round_renderer import determine_round_winner

REPO_ROOT = Path(__file__).resolve().parents[1]
LUA_DIR = REPO_ROOT / "lua"


def test_authoritative_ko_flags_magic_pixel_and_double_ko() -> None:
    # P1 alive at 0 HP magic pixel (p1_ko=0), P2 KO'd (p2_ko=1) -> P1 wins
    df_p1_magic = pd.DataFrame(
        {
            "game_frame": [1000, 1001, 1002, 1003],
            "p1_hp": [0, 0, 0, 0],
            "p2_hp": [3, 3, 0, 0],
            "p1_ko": [0, 0, 0, 0],
            "p2_ko": [0, 0, 1, 1],
            "timer": [49, 49, 49, 49],
        }
    )
    assert determine_round_winner(df_p1_magic) == 1

    # Symmetric: P2 alive at 0 HP magic pixel (p2_ko=0), P1 KO'd (p1_ko=1) -> P2 wins
    df_p2_magic = pd.DataFrame(
        {
            "game_frame": [2000, 2001, 2002, 2003],
            "p1_hp": [5, 5, 0, 0],
            "p2_hp": [0, 0, 0, 0],
            "p1_ko": [0, 0, 1, 1],
            "p2_ko": [0, 0, 0, 0],
            "timer": [32, 32, 32, 32],
        }
    )
    assert determine_round_winner(df_p2_magic) == 2

    # Genuine Double KO: both p1_ko=1 and p2_ko=1 -> Draw (0)
    df_dko = pd.DataFrame(
        {
            "game_frame": [3000, 3001, 3002],
            "p1_hp": [4, 0, 0],
            "p2_hp": [6, 0, 0],
            "p1_ko": [0, 1, 1],
            "p2_ko": [0, 1, 1],
            "timer": [60, 60, 60],
        }
    )
    assert determine_round_winner(df_dko) == 0


def test_authoritative_rounds_won_in_tail_cross_round_and_reset_guard() -> None:
    # 1. In-tail increment (CPS-3 increments 0x02011383 / 0x02011385 on +1f after KO)
    df_in_tail_p1 = pd.DataFrame(
        {
            "game_frame": [100, 101, 102, 103],
            "p1_hp": [0, 0, 0, 0],
            "p2_hp": [3, 0, 0, 0],
            "p1_ko": [0, 0, 0, 0],
            "p2_ko": [0, 1, 1, 1],
            "p1_rounds_won": [0, 0, 1, 1],
            "p2_rounds_won": [0, 0, 0, 0],
        }
    )
    assert determine_round_winner(df_in_tail_p1) == 1

    df_in_tail_p2 = pd.DataFrame(
        {
            "game_frame": [100, 101, 102, 103],
            "p1_hp": [10, 0, 0, 0],
            "p2_hp": [40, 40, 40, 40],
            "p1_ko": [0, 1, 1, 1],
            "p2_ko": [0, 0, 0, 0],
            "p1_rounds_won": [1, 1, 1, 1],
            "p2_rounds_won": [0, 0, 1, 1],
        }
    )
    assert determine_round_winner(df_in_tail_p2) == 2

    # 2. Cross-round delta via next_df_r in same match (gap < 800, same chars, no reset)
    df_cur = pd.DataFrame(
        {
            "game_frame": [5000, 5001],
            "p1_char": [10, 10],
            "p2_char": [14, 14],
            "p1_hp": [0, 0],
            "p2_hp": [0, 0],
            "p1_rounds_won": [0, 0],
            "p2_rounds_won": [0, 0],
        }
    )
    df_nxt_same = pd.DataFrame(
        {
            "game_frame": [5450, 5451],
            "p1_char": [10, 10],
            "p2_char": [14, 14],
            "p1_hp": [160, 160],
            "p2_hp": [160, 160],
            "p1_rounds_won": [1, 1],
            "p2_rounds_won": [0, 0],
        }
    )
    assert determine_round_winner(df_cur, df_nxt_same) == 1

    # 3. Reset guard: next_df_r belongs to a NEW match (reset to 0,0 or gap >= 800) -> falls back cleanly to KO flags
    df_end_of_match = pd.DataFrame(
        {
            "game_frame": [10000, 10001],
            "p1_char": [10, 10],
            "p2_char": [14, 14],
            "p1_hp": [160, 0],
            "p2_hp": [160, 20],
            "p1_ko": [0, 1],
            "p2_ko": [0, 0],
            "p1_rounds_won": [1, 1],
            "p2_rounds_won": [1, 1],
        }
    )
    df_new_match = pd.DataFrame(
        {
            "game_frame": [11200, 11201],
            "p1_char": [10, 10],
            "p2_char": [14, 14],
            "p1_hp": [160, 160],
            "p2_hp": [160, 160],
            "p1_rounds_won": [0, 0],
            "p2_rounds_won": [0, 0],
        }
    )
    assert determine_round_winner(df_end_of_match, df_new_match) == 2

    # 4. Double KO awarding both sides +1 round point (d1 == d2 == 1) -> falls through to KO flags -> 0
    df_dko_both_inc = pd.DataFrame(
        {
            "game_frame": [200, 201, 202],
            "p1_hp": [5, 0, 0],
            "p2_hp": [5, 0, 0],
            "p1_ko": [0, 1, 1],
            "p2_ko": [0, 1, 1],
            "p1_rounds_won": [0, 0, 1],
            "p2_rounds_won": [0, 0, 1],
        }
    )
    assert determine_round_winner(df_dko_both_inc) == 0


def test_time_over_hp_percentage_comparison() -> None:
    # Akuma (136 max HP) at 70 HP (51.5%) beats Hugo (192 max HP) at 90 HP (46.9%) on Time Over
    df_to_p1 = pd.DataFrame(
        {
            "p1_hp": [136, 100, 70],
            "p2_hp": [192, 140, 90],
            "p1_ko": [0, 0, 0],
            "p2_ko": [0, 0, 0],
            "timer": [99, 40, 0],
        }
    )
    assert determine_round_winner(df_to_p1) == 1

    # Exact percentage tie (68/136 == 96/192 == 50%) -> Draw (0)
    df_to_tie = pd.DataFrame(
        {
            "p1_hp": [136, 68],
            "p2_hp": [192, 96],
            "p1_ko": [0, 0],
            "p2_ko": [0, 0],
            "timer": [99, 0],
        }
    )
    assert determine_round_winner(df_to_tie) == 0

    # Magic-pixel 0 vs 0 Time Over (timer == 0) -> Draw (0)
    df_to_zero = pd.DataFrame(
        {
            "p1_hp": [160, 0, 0, 0, 0, 0, 0],
            "p2_hp": [160, 10, 10, 10, 10, 10, 0],
            "p1_ko": [0, 0, 0, 0, 0, 0, 0],
            "p2_ko": [0, 0, 0, 0, 0, 0, 0],
            "timer": [99, 5, 4, 3, 2, 1, 0],
        }
    )
    assert determine_round_winner(df_to_zero) == 0


def test_legacy_parquet_fallback_magic_pixel_vs_double_ko() -> None:
    # Exact reproduction of 1795996744031-5200 M4R1 without p1_ko/p2_ko:
    # P1 sits at 0 HP for 50 frames while P2 is at 3 HP and drops 3 -> 0 on the KO frame.
    p1_hp = [160] + [0] * 50 + [0] * 15
    p2_hp = [160] + [3] * 50 + [0] * 15
    df_legacy_p1 = pd.DataFrame(
        {
            "game_frame": list(range(36182, 36182 + len(p1_hp))),
            "p1_hp": p1_hp,
            "p2_hp": p2_hp,
            "timer": [49] * len(p1_hp),
        }
    )
    assert determine_round_winner(df_legacy_p1) == 1

    # Zero-filled legacy CSV conversion (p1_ko=0, p2_ko=0, timer>0) also resolves cleanly
    df_legacy_zerofill = df_legacy_p1.assign(p1_ko=0, p2_ko=0, p1_rounds_won=0, p2_rounds_won=0)
    assert determine_round_winner(df_legacy_zerofill) == 1

    # Symmetric P2 magic-pixel survival -> 2
    df_legacy_p2 = pd.DataFrame(
        {
            "game_frame": list(range(1000, 1000 + len(p1_hp))),
            "p1_hp": p2_hp,
            "p2_hp": p1_hp,
            "timer": [49] * len(p1_hp),
        }
    )
    assert determine_round_winner(df_legacy_p2) == 2

    # Simultaneous trade Double KO (both drop to 0 within 2 frames) -> 0
    df_trade = pd.DataFrame(
        {
            "game_frame": [100, 101, 102, 103, 104, 105],
            "p1_hp": [160, 12, 12, 0, 0, 0],
            "p2_hp": [160, 8, 0, 0, 0, 0],
            "timer": [70, 70, 70, 70, 70, 70],
        }
    )
    assert determine_round_winner(df_trade) == 0


def test_convert_csv_to_parquet_new_and_legacy_columns(tmp_path: Path) -> None:
    new_cols = list(SCHEMA_DTYPES.keys())
    legacy_cols = [c for c in new_cols if c not in ("p1_ko", "p2_ko", "p1_rounds_won", "p2_rounds_won")]

    def _base_row(emu_f: int, gf: int, p1_hp: int, p2_hp: int) -> dict[str, int]:
        row = {c: 0 for c in legacy_cols}
        row.update(
            {
                "emu_frame": emu_f,
                "game_frame": gf,
                "round_id": 1,
                "in_match": 1 if p2_hp > 0 else 0,
                "match_state": 2 if p2_hp > 0 else 6,
                "timer": 49,
                "p1_char": 10,
                "p2_char": 14,
                "p1_hp": p1_hp,
                "p2_hp": p2_hp,
            }
        )
        return row

    # 1. New CSV with p1_ko/p2_ko/rounds_won
    new_rows = [
        {**_base_row(1, 100, 0, 3), "p1_ko": 0, "p2_ko": 0, "p1_rounds_won": 0, "p2_rounds_won": 0},
        {**_base_row(2, 101, 0, 0), "p1_ko": 0, "p2_ko": 1, "p1_rounds_won": 0, "p2_rounds_won": 0},
        {**_base_row(3, 102, 0, 0), "p1_ko": 0, "p2_ko": 1, "p1_rounds_won": 1, "p2_rounds_won": 0},
    ]
    new_csv = tmp_path / "new.csv"
    pd.DataFrame(new_rows, columns=new_cols).to_csv(new_csv, index=False)
    new_pq = tmp_path / "new.parquet"
    summary_new = convert_csv_to_parquet(new_csv, new_pq, quark_id="test-new")
    assert summary_new["rows"] == 3
    df_new = pd.read_parquet(new_pq)
    assert list(df_new["p2_ko"]) == [0, 1, 1]
    assert list(df_new["p1_rounds_won"]) == [0, 0, 1]
    assert str(df_new["p1_ko"].dtype) == "uint8"
    assert determine_round_winner(df_new) == 1

    # 2. Legacy CSV without the 4 new columns converts cleanly without error
    legacy_rows = [_base_row(1, 100, 160, 160), _base_row(2, 101, 0, 3), _base_row(3, 102, 0, 3)] + [
        _base_row(4 + i, 103 + i, 0, 3) for i in range(6)
    ] + [_base_row(10, 109, 0, 0)]
    legacy_csv = tmp_path / "legacy.csv"
    pd.DataFrame(legacy_rows, columns=legacy_cols).to_csv(legacy_csv, index=False)
    legacy_pq = tmp_path / "legacy.parquet"
    summary_legacy = convert_csv_to_parquet(legacy_csv, legacy_pq, quark_id="test-legacy")
    assert summary_legacy["rows"] == len(legacy_rows)
    df_legacy = pd.read_parquet(legacy_pq)
    for col in ("p1_ko", "p2_ko", "p1_rounds_won", "p2_rounds_won"):
        assert col in df_legacy.columns
        assert str(df_legacy[col].dtype) == "uint8"
    assert determine_round_winner(df_legacy) == 1


def test_lua_telemetry_header_and_format_match_schema() -> None:
    map_src = (LUA_DIR / "sfiii3nr1_map.lua").read_text(encoding="utf-8")
    dump_src = (LUA_DIR / "dump_telemetry.lua").read_text(encoding="utf-8")

    # Verified rounds_won addresses & KO preservation present
    assert "0x02011383" in map_src
    assert "0x02011385" in map_src
    assert "raw_hp > 200" in map_src

    # Strict Lua 5.1 syntax check (strip comments)
    for name, src in (("sfiii3nr1_map.lua", map_src), ("dump_telemetry.lua", dump_src)):
        code_only = "\n".join(line.split("--", 1)[0] for line in src.splitlines())
        assert "//" not in code_only, f"Lua 5.3 integer division found in {name}"
        assert "<<" not in code_only and ">>" not in code_only, f"Lua 5.3 bit shift found in {name}"

    # Extract CSV_HEADER column list and verify exact match with SCHEMA_DTYPES
    m_hdr = re.search(r"local CSV_HEADER = table\.concat\(\{([\s\S]*?)\},\s*\",\"\)", dump_src)
    assert m_hdr is not None
    hdr_cols = re.findall(r'"([a-z0-9_]+)"', m_hdr.group(1))
    assert hdr_cols == list(SCHEMA_DTYPES.keys())

    # Verify per-frame string.format has the exact same number of %d placeholders
    m_fmt = re.search(r'local line = string\.format\(\s*"([^"]+)"', dump_src)
    assert m_fmt is not None
    fmt_placeholders = re.findall(r"%d", m_fmt.group(1))
    assert len(fmt_placeholders) == len(hdr_cols)


def test_real_magic_pixel_parquet_if_present() -> None:
    pq_path = REPO_ROOT / "data" / "personal" / "1795996744031-5200.parquet"
    if not pq_path.is_file():
        pytest.skip("Local personal replay 1795996744031-5200.parquet not present")
    df = pd.read_parquet(pq_path)
    rids = sorted(int(r) for r in df["round_id"].unique())
    winners = []
    for idx, rid in enumerate(rids):
        df_r = df[df["round_id"] == rid]
        next_df_r = df[df["round_id"] == rids[idx + 1]] if idx + 1 < len(rids) else None
        winners.append(determine_round_winner(df_r, next_df_r))
    # Round 8 (M4R1) is the Yang magic-pixel victory over Akuma -> must be 1 (not 0!)
    assert winners[7] == 1
    assert winners == [2, 1, 1, 2, 2, 1, 1, 1, 1, 1, 1]
