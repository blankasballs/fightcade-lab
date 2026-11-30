"""Tests for the RAM Truth Hardening batch (match grouping, markers, dummy, overlays, takeover KO, studio UI)."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess

import pandas as pd

from fightcade_analysis.byoc_r2 import _build_compact_cloud_manifest
from fightcade_analysis.perspective import group_rounds_into_matches
from fightcade_analysis.round_renderer import (
    _PROG_CSV_COLS,
    determine_round_winner,
    extract_round_timeline_markers,
)
from fightcade_analysis.takeover_responses import (
    compute_perspective_ko_flags,
    render_takeover_response,
    validate_takeover_export,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
LUA_DIR = REPO_ROOT / "lua"
WEB_DIR = REPO_ROOT / "src" / "fightcade_analysis" / "web"
NODE_BIN = shutil.which("node")


def _run_node(script: str) -> dict:
    assert NODE_BIN, "node is required for JS VM tests"
    proc = subprocess.run(
        [NODE_BIN, "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, f"node failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


# ---------------------------------------------------------------------------
# 1. RAM rounds_won-backed FT2 Match Grouping & Compact BYOC Manifest
# ---------------------------------------------------------------------------

def test_group_rounds_ram_double_ko_quick_rematch_sa_switch_and_unfinished() -> None:
    rounds = [
        # Match 1: R1 Double KO -> R2 starts at RAM (1, 1) and P1 wins -> Match 1 ends 2-1 P1!
        {
            "round_id": 1, "start_gf": 1000, "end_gf": 2000, "p1_char": 10, "p2_char": 14,
            "p1_sa": 3, "p2_sa": 1, "p1_rounds_won_start": 0, "p2_rounds_won_start": 0, "winner": 0, "duration_s": 16.0,
        },
        {
            "round_id": 2, "start_gf": 2300, "end_gf": 3300, "p1_char": 10, "p2_char": 14,
            "p1_sa": 3, "p2_sa": 1, "p1_rounds_won_start": 1, "p2_rounds_won_start": 1, "winner": 1, "duration_s": 16.0,
        },
        # Match 2: Quick same-char rematch (gap=300 < 800!) starts cleanly because RAM counters reset to (0, 0)
        {
            "round_id": 3, "start_gf": 3600, "end_gf": 4600, "p1_char": 10, "p2_char": 14,
            "p1_sa": 3, "p2_sa": 1, "p1_rounds_won_start": 0, "p2_rounds_won_start": 0, "winner": 2, "duration_s": 16.0,
        },
        {
            "round_id": 4, "start_gf": 4900, "end_gf": 5900, "p1_char": 10, "p2_char": 14,
            "p1_sa": 3, "p2_sa": 1, "p1_rounds_won_start": 0, "p2_rounds_won_start": 1, "winner": 2, "duration_s": 16.0,
        },
        # Match 3: SA-only switch (p2_sa 1 -> 2, even without RAM reset) splits cleanly & ends unfinished 1-0!
        {
            "round_id": 5, "start_gf": 6200, "end_gf": 7200, "p1_char": 10, "p2_char": 14,
            "p1_sa": 3, "p2_sa": 2, "p1_rounds_won_start": 0, "p2_rounds_won_start": 0, "winner": 1, "duration_s": 16.0,
        },
    ]

    annotated, matches = group_rounds_into_matches(rounds, viewer_side=1)
    assert len(matches) == 3
    assert [m["round_ids"] for m in matches] == [[1, 2], [3, 4], [5]]

    # Match 1: R1 Double KO synced to (1,1) on R2 + P1 win -> 2-1 P1 win
    assert matches[0]["p1_rounds_won"] == 2
    assert matches[0]["p2_rounds_won"] == 1
    assert matches[0]["winner"] == 1
    assert matches[0]["self_won"] is True
    assert (matches[0]["running_p1_score"], matches[0]["running_p2_score"]) == (1, 0)

    # Match 2: 0-2 P2 win
    assert matches[1]["p1_rounds_won"] == 0
    assert matches[1]["p2_rounds_won"] == 2
    assert matches[1]["winner"] == 2
    assert matches[1]["self_won"] is False
    assert (matches[1]["running_p1_score"], matches[1]["running_p2_score"]) == (1, 1)

    # Match 3: Unfinished 1-0 disconnect -> winner=0, self_won=None, running score stays (1, 1)
    assert matches[2]["p1_rounds_won"] == 1
    assert matches[2]["p2_rounds_won"] == 0
    assert matches[2]["winner"] == 0
    assert matches[2]["self_won"] is None
    assert (matches[2]["running_p1_score"], matches[2]["running_p2_score"]) == (1, 1)

    # SA-only switch without p1_rounds_won_start still splits cleanly
    sa_only_rounds = [
        {"round_id": 1, "start_gf": 100, "end_gf": 500, "p1_char": 14, "p2_char": 16, "p1_sa": 1, "p2_sa": 2, "winner": 1},
        {"round_id": 2, "start_gf": 700, "end_gf": 1100, "p1_char": 14, "p2_char": 16, "p1_sa": 2, "p2_sa": 2, "winner": 1},
    ]
    _, sa_matches = group_rounds_into_matches(sa_only_rounds, viewer_side=1)
    assert [m["round_ids"] for m in sa_matches] == [[1], [2]]

    # Compact BYOC manifest passes p1_rounds_won_start / p2_rounds_won_start / p1_sa / p2_sa through
    compact = _build_compact_cloud_manifest(
        {"version": 3, "perspective": 1, "rounds": annotated},
        "test-qid-1",
        {r["round_id"]: (f"replays/test-qid-1/r{r['round_id']:02d}.mp4", None) for r in annotated},
    )
    assert compact["rounds"][1]["p1_rounds_won_start"] == 1
    assert compact["rounds"][1]["p2_rounds_won_start"] == 1
    assert compact["rounds"][1]["p1_sa"] == 3
    assert compact["rounds"][1]["p2_sa"] == 1


# ---------------------------------------------------------------------------
# 2. _PROG_CSV_COLS & Gill Resurrection / Mid-Round Abort Edge Cases
# ---------------------------------------------------------------------------

def test_prog_csv_cols_and_gill_resurrection_ko_guard() -> None:
    required_cols = {
        "p1_ko", "p2_ko", "p1_rounds_won", "p2_rounds_won",
        "timer", "p1_sa", "p2_sa",
        "p1_recv_hits", "p2_recv_hits", "p1_being_thrown", "p2_being_thrown",
    }
    assert required_cols.issubset(_PROG_CSV_COLS)

    # Gill Resurrection: p1_ko was 1 earlier in the last 20 frames, then resurrected to 0 while KO'ing P2
    df_gill = pd.DataFrame(
        {
            "game_frame": list(range(1000, 1010)),
            "p1_hp": [10, 0, 0, 40, 80, 100, 100, 100, 100, 100],
            "p2_hp": [50, 50, 50, 50, 50, 50, 30, 10, 0, 0],
            "p1_ko": [0, 1, 1, 0, 0, 0, 0, 0, 0, 0],
            "p2_ko": [0, 0, 0, 0, 0, 0, 0, 0, 1, 1],
            "timer": [40] * 10,
        }
    )
    assert determine_round_winner(df_gill) == 1

    # Gill resurrects and then time runs out with P1 ahead -> P1 wins (not falsely treated as KO'd!)
    df_gill_to = pd.DataFrame(
        {
            "game_frame": list(range(2000, 2006)),
            "p1_hp": [5, 0, 60, 90, 90, 90],
            "p2_hp": [40, 40, 40, 40, 40, 40],
            "p1_ko": [0, 1, 0, 0, 0, 0],
            "p2_ko": [0, 0, 0, 0, 0, 0],
            "timer": [3, 2, 2, 1, 1, 0],
        }
    )
    assert determine_round_winner(df_gill_to) == 1


# ---------------------------------------------------------------------------
# 3. Authoritative RAM Timeline Damage Markers (Chip Filter + Long Combo Merge)
# ---------------------------------------------------------------------------

def test_timeline_damage_markers_chip_filter_and_superfreeze_merge() -> None:
    # A. Blocked multi-hit chip Super (Chun SA2): -18 HP across 9 hits while blocking=1, recv_hits unchanged -> 0 markers!
    n_blk = 60
    p1_hp_blk = [160] * n_blk
    for step in range(9):
        for f in range(10 + step * 4, n_blk):
            p1_hp_blk[f] -= 2
    df_chip = pd.DataFrame(
        {
            "game_frame": list(range(1000, 1000 + n_blk)),
            "p1_hp": p1_hp_blk,
            "p2_hp": [160] * n_blk,
            "p1_blocking": [0] * 9 + [1] * (n_blk - 9),
            "p2_blocking": [0] * n_blk,
            "p1_recv_hits": [0] * n_blk,
            "p2_recv_hits": [0] * n_blk,
            "p1_being_thrown": [0] * n_blk,
            "p2_being_thrown": [0] * n_blk,
            "p1_combo": [0] * n_blk,
            "p2_combo": [0] * n_blk,
            "p1_superfreeze": [0] * n_blk,
            "p2_superfreeze": [0] * n_blk,
        }
    )
    res_chip = extract_round_timeline_markers(df_chip)
    dmg_chip = [m for m in res_chip["markers"] if m["kind"] == "dmg"]
    assert dmg_chip == [], f"Blocked multi-hit chip Super emitted false hit markers: {dmg_chip}"

    # B. Long Super Art combo across a 70f superfreeze gap -> stays 1 unified marker!
    n_cmb = 120
    p1_hp_cmb = [160] * 10 + [145] * 70 + [110] * 40
    p1_rh_cmb = [0] * 10 + [1] * 70 + [2] * 40
    p2_cmb_arr = [0] * 10 + [1] * 70 + [2] * 20 + [0] * 20
    p2_sfz_arr = [0] * 12 + [1] * 45 + [0] * (n_cmb - 57)
    df_combo = pd.DataFrame(
        {
            "game_frame": list(range(2000, 2000 + n_cmb)),
            "p1_hp": p1_hp_cmb,
            "p2_hp": [160] * n_cmb,
            "p1_blocking": [0] * n_cmb,
            "p2_blocking": [0] * n_cmb,
            "p1_recv_hits": p1_rh_cmb,
            "p2_recv_hits": [0] * n_cmb,
            "p1_being_thrown": [0] * n_cmb,
            "p2_being_thrown": [0] * n_cmb,
            "p1_combo": [0] * n_cmb,
            "p2_combo": p2_cmb_arr,
            "p1_superfreeze": [0] * n_cmb,
            "p2_superfreeze": p2_sfz_arr,
        }
    )
    res_combo = extract_round_timeline_markers(df_combo)
    dmg_combo = [m for m in res_combo["markers"] if m["kind"] == "dmg" and m["side"] == 1]
    assert len(dmg_combo) == 1
    assert dmg_combo[0]["gf"] == 2010
    assert dmg_combo[0]["value"] == 50

    # C. Legacy Parquet without recv_hits still works via fallback
    df_legacy = pd.DataFrame(
        {
            "game_frame": [100, 101, 102, 103, 104],
            "p1_hp": [160, 160, 140, 140, 140],
            "p2_hp": [160, 160, 160, 160, 160],
        }
    )
    res_leg = extract_round_timeline_markers(df_legacy)
    dmg_leg = [m for m in res_leg["markers"] if m["kind"] == "dmg"]
    assert len(dmg_leg) == 1 and dmg_leg[0]["value"] == 20


# ---------------------------------------------------------------------------
# 4. Lua Static Checks (Sandbox Dummy, Overlay KO Frame, Rep KO Export)
# ---------------------------------------------------------------------------

def test_lua_dummy_overlay_and_takeover_hardening() -> None:
    bridge_src = (LUA_DIR / "grouflon_training_bridge.lua").read_text(encoding="utf-8")
    overlay_src = (LUA_DIR / "sfiii3nr1_overlay.lua").read_text(encoding="utf-8")
    takeover_src = (LUA_DIR / "replay_takeover.lua").read_text(encoding="utf-8")

    # Sandbox dummy fixes
    assert "p_obj.flip_input" in bridge_src
    assert "dummy.has_just_woke_up" in bridge_src
    assert "has_just_woken_up" not in bridge_src
    assert "life < 160 or life > 200" in bridge_src

    # KO-frame overlay fix
    assert "(mstate == 0x02 or mstate == 0x03)" in overlay_src

    # Takeover rep KO export
    assert '"end_p1_ko": %d' in takeover_src
    assert '"end_p2_ko": %d' in takeover_src
    assert "read_hp_and_ko" in takeover_src

    # Strict Lua 5.1 check across all 3 scripts
    for name, src in (
        ("grouflon_training_bridge.lua", bridge_src),
        ("sfiii3nr1_overlay.lua", overlay_src),
        ("replay_takeover.lua", takeover_src),
    ):
        code_only = "\n".join(line.split("--", 1)[0] for line in src.splitlines())
        assert "//" not in code_only, f"Lua 5.3 integer division found in {name}"
        assert "<<" not in code_only and ">>" not in code_only, f"Lua 5.3 bit shift found in {name}"


# ---------------------------------------------------------------------------
# 5 & 6. Takeover Response KO Flags + Studio UI (_formatHpSwingPill & Set Complete)
# ---------------------------------------------------------------------------

def test_takeover_response_ko_flags_and_studio_ui_display(tmp_path: Path) -> None:
    exp_dir = tmp_path / "selections" / "takeover_exports"
    exp_dir.mkdir(parents=True)
    fs_p = exp_dir / "s.fs"
    inp_p = exp_dir / "r.inputs"
    fs_p.write_bytes(b"FS")
    inp_p.write_text("100,0,0\n101,0,0\n", encoding="utf-8")

    raw_doc = {
        "export_id": "resp_magic_ko_1",
        "quark_id": "1795996744031-5200",
        "round_id": 8,
        "perspective": 2,
        "savestate_path": str(fs_p),
        "inputs_path": str(inp_p),
        "start_gf": 36000,
        "end_gf": 36120,
        "frame_count": 120,
        "start_p1_hp": 0,
        "start_p2_hp": 40,
        "end_p1_hp": 0,
        "end_p2_hp": 40,
        "end_p1_ko": 1,
        "end_p2_ko": 0,
    }
    exp = validate_takeover_export(raw_doc, data_dir=tmp_path)
    assert exp["end_p1_ko"] == 1
    assert exp["end_p2_ko"] == 0
    # Perspective = 2 -> P1 is opp (KO=1), P2 is self (KO=0)
    assert compute_perspective_ko_flags(exp) == (0, 1)

    exp_json = exp_dir / "resp_magic_ko_1.json"
    exp_json.write_text(json.dumps(raw_doc), encoding="utf-8")
    res = render_takeover_response(
        exp_json,
        data_dir=tmp_path,
        render_media_fn=lambda **kw: {
            "first_gf": 36000,
            "last_gf": 36120,
            "frame_count": 120,
            "overlay_path": None,
            "render_s": 0.1,
        },
    )
    assert res["annotation"]["self_ko"] == 0
    assert res["annotation"]["opp_ko"] == 1

    # Node VM check for studio.js _formatHpSwingPill + Set Complete set_self_wins/set_opp_wins
    js = r"""
const vm = require("vm");
const fs = require("fs");

const overlayEl = {
  innerHTML: "",
  classList: {
    _s: new Set(["hidden"]),
    add(c) { this._s.add(c); },
    remove(c) { this._s.delete(c); },
    contains(c) { return this._s.has(c); },
  },
};
const ctx = {
  console, Math, Date, JSON, Set, Map, Array, Object, Number, String, Boolean, RegExp, URL, URLSearchParams,
  encodeURIComponent, decodeURIComponent,
  setTimeout: () => 1,
  clearTimeout: () => {},
  setInterval: () => 1,
  clearInterval: () => {},
  requestAnimationFrame: () => 1,
  localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
  navigator: { userAgent: "Mozilla/5.0" },
  window: {
    location: { protocol: "http:", hostname: "127.0.0.1", origin: "http://127.0.0.1:8765", pathname: "/", search: "", hash: "" },
    innerWidth: 1440,
    matchMedia: () => ({ matches: false }),
    addEventListener: () => {},
  },
  document: {
    getElementById: (id) => (id === "studioNextRoundOverlay" ? overlayEl : null),
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
    body: { classList: { toggle() {}, add() {}, remove() {} } },
    documentElement: { setAttribute() {} },
  },
};
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(STATE_JS, "utf8"), ctx);
vm.runInContext(fs.readFileSync(STUDIO_JS, "utf8"), ctx);

const pillMagicKo = ctx._formatHpSwingPill({ hp_delta_self: 0, hp_delta_opp: 0, self_ko: 0, opp_ko: 1 });
const pillDmgKo = ctx._formatHpSwingPill({ hp_delta_self: 0, hp_delta_opp: -32, self_ko: 0, opp_ko: 1 });
const pillSelfKo = ctx._formatHpSwingPill({ hp_delta_self: -40, hp_delta_opp: 0, self_ko: 1, opp_ko: 0 });
const pillHeal = ctx._formatHpSwingPill({ hp_delta_self: 24, hp_delta_opp: 0, self_ko: 0, opp_ko: 0 });

vm.runInContext(`
  state.activeView = "studio";
  state.activeManifest = {
    in_progress: false,
    set_self_wins: 3,
    set_opp_wins: 2,
    rounds: [{ round_id: 1 }, { round_id: 2 }],
  };
  state.activeRoundIdx = 1;
  showStudioNextRoundOverlay();
`, ctx);

console.log(JSON.stringify({
  pillMagicKo,
  pillDmgKo,
  pillSelfKo,
  pillHeal,
  setCompleteHtml: overlayEl.innerHTML,
}));
""".replace("STATE_JS", json.dumps(str(WEB_DIR / "js" / "state.js"))).replace(
        "STUDIO_JS", json.dumps(str(WEB_DIR / "js" / "studio.js"))
    )
    out = _run_node(js)
    assert ">KO<" in out["pillMagicKo"] and "hp-swing-good" in out["pillMagicKo"]
    assert "-32 opp HP · KO" in out["pillDmgKo"] and "hp-swing-good" in out["pillDmgKo"]
    assert "KO" in out["pillSelfKo"]
    assert "+24 HP healed" in out["pillHeal"] and "hp-swing-good" in out["pillHeal"]
    assert "2 rounds · 3–2" in out["setCompleteHtml"]
