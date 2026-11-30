"""Regression tests for P2 Takeover Labbed Response export sync (Lua 5.1 falsy-boolean ternary bug)."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys

import pytest

from fightcade_analysis.env_config import inspect_environment, resolve_default_fast_fbneo_exe

REPO_ROOT = Path(__file__).resolve().parents[1]
LUA_DIR = REPO_ROOT / "lua"


def _extract_lua_block(src: str, start_marker: str, end_marker: str) -> str:
    s_idx = src.index(start_marker)
    e_idx = src.index(end_marker, s_idx) + len(end_marker)
    return src[s_idx:e_idx]


def test_lua_no_falsy_boolean_nil_ternaries() -> None:
    """Guard all lua/*.lua files against Lua 5.1 `(x ~= nil) and x or fallback` falsy-boolean bugs."""
    takeover_src = (LUA_DIR / "replay_takeover.lua").read_text(encoding="utf-8")
    annotate_src = (LUA_DIR / "annotate_replay.lua").read_text(encoding="utf-8")

    # 1. build_effective_input must use explicit if/else for both P1 and P2 keys
    assert "if out_tbl[k1] ~= nil then" in takeover_src
    assert "if out_tbl[k2] ~= nil then" in takeover_src
    assert "and out_tbl[k1] or" not in takeover_src
    assert "and out_tbl[k2] or" not in takeover_src

    # 2. INIT_START_PAUSED must not use `and (...) or true` falsy-boolean ternary
    assert 'if START_PAUSED_ENV ~= "" then' in takeover_src
    assert re.search(r"INIT_START_PAUSED\s*=.*\bor\s+true\b", takeover_src) is None

    # 3. annotate_replay.lua keep_paused must use explicit if/else
    assert "if keep_paused ~= nil then" in annotate_src
    assert "and keep_paused or" not in annotate_src

    # 4. Global sweep across every lua/*.lua file for `(ident ~= nil) and ident or`
    falsy_nil_ternary = re.compile(r"\(\s*([A-Za-z_][A-Za-z0-9_.\[\]]*)\s*~=\s*nil\s*\)\s*and\s+\1\s+or\b")
    for lua_file in sorted(LUA_DIR.glob("*.lua")):
        code = "\n".join(line.split("--", 1)[0] for line in lua_file.read_text(encoding="utf-8").splitlines())
        m = falsy_nil_ternary.search(code)
        assert m is None, f"Falsy-boolean Lua ternary in {lua_file.name}: {m.group(0)}"


def test_build_effective_input_live_lua51_behavior(tmp_path: Path) -> None:
    """Execute actual `build_effective_input` & `encode_input_mask` from replay_takeover.lua in real Lua 5.1."""
    if sys.platform != "win32":
        pytest.skip("fcadefbneo_fast.exe Lua 5.1 verification is Windows-only")
    fast_exe = resolve_default_fast_fbneo_exe()
    if not fast_exe.is_file():
        pytest.skip("fcadefbneo_fast.exe not installed locally")
    env_info = inspect_environment()
    if not env_info.get("rom_found"):
        pytest.skip("sfiii3nr1 ROM not installed locally")

    src = (LUA_DIR / "replay_takeover.lua").read_text(encoding="utf-8")
    button_bits_block = _extract_lua_block(src, "local BUTTON_BITS = {", "\n}\n")
    encode_block = _extract_lua_block(src, "local function encode_input_mask(", "\nend\n")
    build_eff_block = _extract_lua_block(src, "local function build_effective_input(", "\nend\n")

    out_path = tmp_path / "lua51_verify.txt"
    harness_path = tmp_path / "verify_build_eff.lua"
    harness_lua = "\n".join(
        [
            button_bits_block,
            encode_block,
            build_eff_block,
            f'local OUT = {str(out_path)!r}',
            "local results = {}",
            # Case 1: USER_PLAYER == 2 — user presses physical P1 Right (copied to P2 Right),
            # while P1 opponent's recorded replay has P1 Right = false.
            # eff["P1 Right"] MUST stay false (mask 0) and eff["P2 Right"] MUST be true (mask 8).
            'local eff1 = build_effective_input({ ["P1 Right"] = true }, { ["P1 Right"] = false, ["P2 Right"] = true })',
            'results[#results + 1] = string.format("case1:%s,%s,%d,%d", tostring(eff1["P1 Right"]), tostring(eff1["P2 Right"]), encode_input_mask(eff1, "P1"), encode_input_mask(eff1, "P2"))',
            # Case 2: P1 opponent recorded P1 Right = true while user's physical P1 Right = false
            'local eff2 = build_effective_input({ ["P1 Right"] = false }, { ["P1 Right"] = true, ["P2 Right"] = false })',
            'results[#results + 1] = string.format("case2:%s,%s,%d,%d", tostring(eff2["P1 Right"]), tostring(eff2["P2 Right"]), encode_input_mask(eff2, "P1"), encode_input_mask(eff2, "P2"))',
            # Case 3: USER_PLAYER == 1 — out_tbl leaves P1 keys nil (pass-through live P1), overrides P2 Weak Punch = false
            'local eff3 = build_effective_input({ ["P1 Weak Punch"] = true, ["P2 Weak Punch"] = true }, { ["P2 Weak Punch"] = false })',
            'results[#results + 1] = string.format("case3:%s,%s,%d,%d", tostring(eff3["P1 Weak Punch"]), tostring(eff3["P2 Weak Punch"]), encode_input_mask(eff3, "P1"), encode_input_mask(eff3, "P2"))',
            'local f = io.open(OUT, "w")',
            'if f then f:write(table.concat(results, "\\n") .. "\\n"); f:close() end',
            "os.exit(0)",
        ]
    )
    harness_path.write_text(harness_lua, encoding="utf-8")

    proc = subprocess.run(
        [str(fast_exe), "-headless", "-maxspeed", "sfiii3nr1", str(harness_path)],
        cwd=str(fast_exe.parent),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=25,
        check=False,
    )
    assert proc.returncode == 0, f"fcadefbneo_fast.exe failed (rc={proc.returncode}): {proc.stderr}"
    assert out_path.is_file(), "Lua 5.1 verification output file was not written"
    lines = [ln.strip() for ln in out_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert lines == [
        "case1:false,true,0,8",
        "case2:true,false,8,0",
        "case3:true,false,16,0",
    ]
