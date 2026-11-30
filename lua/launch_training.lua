-- Fightcade Lab Freeform Training Mode Launcher (Strict Lua 5.1)
--
-- Wraps the user's locally installed Grouflon `3rd_training.lua` (preferred) or
-- Fightcade's built-in `fbneo-training-mode.lua` (fallback), auto-selects the
-- requested P1 + P2 characters and Super Arts (SA1-SA3) on the 3rd Strike
-- (`sfiii3nr1`) character select screen, turbo-skips the VS screen straight into
-- playable training mode, and then becomes a zero-overhead pass-through.
--
-- Never vendors third-party Lua code or savestates. Strict Lua 5.1 only.

local function normalize_dir(p)
  if not p or p == "" then return "" end
  return (string.gsub(p, "[/\\]+$", ""))
end

local function is_abs_path(p)
  if type(p) ~= "string" then return false end
  if string.match(p, "^%a:[/\\]") then return true end
  if string.match(p, "^[/\\]") then return true end
  return false
end

local function file_exists(path)
  if not path or path == "" then return false end
  local f = io.open(path, "rb")
  if f then
    f:close()
    return true
  end
  return false
end

-- ROM-verified 3rd Strike (sfiii3nr1) character select grid (empirically probed via fcadefbneo_fast.exe)
local CHAR_GRID = {
  alex   = { id = 1,  row = 1, col = 0 },
  ryu    = { id = 2,  row = 5, col = 2 },
  yun    = { id = 3,  row = 6, col = 1 },
  dudley = { id = 4,  row = 3, col = 2 },
  necro  = { id = 5,  row = 4, col = 0 },
  hugo   = { id = 6,  row = 1, col = 2 },
  ibuki  = { id = 7,  row = 3, col = 0 },
  elena  = { id = 8,  row = 2, col = 2 },
  oro    = { id = 9,  row = 4, col = 2 },
  yang   = { id = 10, row = 0, col = 1 },
  ken    = { id = 11, row = 0, col = 2 },
  sean   = { id = 12, row = 2, col = 0 },
  urien  = { id = 13, row = 5, col = 0 },
  gouki  = { id = 14, row = 6, col = 0 },
  akuma  = { id = 14, row = 6, col = 0 },
  chunli = { id = 16, row = 3, col = 1 },
  makoto = { id = 17, row = 2, col = 1 },
  q      = { id = 18, row = 4, col = 1 },
  twelve = { id = 19, row = 1, col = 1 },
  remy   = { id = 20, row = 5, col = 1 },
}

local function normalize_char_key(raw, fallback)
  local s = string.lower(tostring(raw or ""))
  s = string.gsub(s, "[^a-z0-9]", "")
  if CHAR_GRID[s] then return s end
  return fallback
end

local function clamp_sa(raw)
  local n = tonumber(raw)
  if not n then return 1 end
  n = math.floor(n)
  if n < 1 then return 1 end
  if n > 3 then return 3 end
  return n
end

local P1_KEY = normalize_char_key(os.getenv("FC_TRAINING_P1_CHAR"), "akuma")
local P2_KEY = normalize_char_key(os.getenv("FC_TRAINING_P2_CHAR"), "chunli")
local P1_SA = clamp_sa(os.getenv("FC_TRAINING_P1_SA"))
local P2_SA = clamp_sa(os.getenv("FC_TRAINING_P2_SA"))
local P1_SPEC = CHAR_GRID[P1_KEY]
local P2_SPEC = CHAR_GRID[P2_KEY]

local REQ_ENGINE = string.lower(tostring(os.getenv("FC_TRAINING_ENGINE") or "auto"))
local GROUFLON_DIR = normalize_dir(os.getenv("FC_GROUFLON_DIR"))
local FBNEO_TR_DIR = normalize_dir(os.getenv("FC_FBNEO_TRAINING_DIR"))
local VERIFY_OUT = os.getenv("FC_TRAINING_VERIFY_OUT") or ""

-- Verified sfiii3nr1 RAM addresses
local ADDR_P1_LOCKED   = 0x020154C6
local ADDR_P2_LOCKED   = 0x020154C8
local ADDR_MATCH_STATE = 0x020154A7
local ADDR_P1_BASE     = 0x02068C6C
local ADDR_P2_BASE     = 0x02069104
local OFF_VALID_PTR    = 0x2A0
local OFF_CHAR_ID      = 0x3C0

local ADDR_P1_ROW = 0x020154CF
local ADDR_P1_COL = 0x0201566B
local ADDR_P1_SA  = 0x020154D3
local ADDR_P1_ST  = 0x0201553D
local ADDR_P1_CID = 0x02011387
local ADDR_P1_LOCKED_SA = 0x0201138B

local ADDR_P2_ROW = 0x020154D1
local ADDR_P2_COL = 0x0201566D
local ADDR_P2_SA  = 0x020154D5
local ADDR_P2_ST  = 0x02015545
local ADDR_P2_CID = 0x02011388
local ADDR_P2_LOCKED_SA = 0x0201138C

local function empty_joypad()
  return {
    ["P1 Up"] = false, ["P1 Down"] = false, ["P1 Left"] = false, ["P1 Right"] = false,
    ["P1 Weak Punch"] = false, ["P1 Medium Punch"] = false, ["P1 Strong Punch"] = false,
    ["P1 Weak Kick"] = false, ["P1 Medium Kick"] = false, ["P1 Strong Kick"] = false,
    ["P1 Start"] = false, ["P1 Coin"] = false,
    ["P2 Up"] = false, ["P2 Down"] = false, ["P2 Left"] = false, ["P2 Right"] = false,
    ["P2 Weak Punch"] = false, ["P2 Medium Punch"] = false, ["P2 Strong Punch"] = false,
    ["P2 Weak Kick"] = false, ["P2 Medium Kick"] = false, ["P2 Strong Kick"] = false,
    ["P2 Start"] = false, ["P2 Coin"] = false,
  }
end

local function check_in_match()
  local p1_l = memory.readbyte(ADDR_P1_LOCKED)
  local p2_l = memory.readbyte(ADDR_P2_LOCKED)
  local mst = memory.readbyte(ADDR_MATCH_STATE)
  if not ((p1_l == 0xFF or p2_l == 0xFF) and mst == 0x02) then
    return false
  end
  local vp1 = memory.readdword(ADDR_P1_BASE + OFF_VALID_PTR)
  local vp2 = memory.readdword(ADDR_P2_BASE + OFF_VALID_PTR)
  return (vp1 ~= 0 and vp2 ~= 0)
end

-- Wrap relative file/script/savestate/png helpers so third-party training scripts resolve
-- cleanly against their own folder regardless of FBNeo's AppDirectory() exe working dir.
local function install_engine_path_wrappers(engine_dir)
  if not engine_dir or engine_dir == "" then return end
  local pfx = engine_dir .. "\\?.lua;" .. engine_dir .. "\\?\\init.lua;"
  if not string.find(package.path, pfx, 1, true) then
    package.path = pfx .. package.path
  end

  local function resolve_rel(path)
    if type(path) ~= "string" or path == "" or is_abs_path(path) then
      return path
    end
    return engine_dir .. "\\" .. path
  end

  local orig_io_open = io.open
  io.open = function(path, mode)
    if type(path) == "string" and path ~= "" and not is_abs_path(path) then
      local cand = engine_dir .. "\\" .. path
      local m = tostring(mode or "r")
      if string.find(m, "w", 1, true) or string.find(m, "a", 1, true) then
        return orig_io_open(cand, mode)
      end
      local f, err = orig_io_open(cand, mode)
      if f then return f end
      return orig_io_open(path, mode)
    end
    return orig_io_open(path, mode)
  end

  local orig_dofile = dofile
  dofile = function(path)
    return orig_dofile(resolve_rel(path))
  end

  if savestate and savestate.create then
    local orig_ss_create = savestate.create
    savestate.create = function(path)
      if type(path) == "string" and path ~= "" and not is_abs_path(path) then
        return orig_ss_create(engine_dir .. "\\" .. path)
      end
      return orig_ss_create(path)
    end
  end

  local ok_gd, gd_mod = pcall(require, "gd")
  if ok_gd and gd_mod and gd_mod.createFromPng and not gd_mod._fc_wrapped then
    local orig_png = gd_mod.createFromPng
    gd_mod.createFromPng = function(path)
      if type(path) == "string" and path ~= "" and not is_abs_path(path) then
        local cand = engine_dir .. "\\" .. path
        local f = orig_io_open(cand, "rb")
        if f then
          f:close()
          path = cand
        end
      end
      return orig_png(path)
    end
    gd_mod._fc_wrapped = true
  end
end

-- Decide which local training engine to load
local active_engine = "standalone"
local active_dir = ""
local engine_script = ""

if (REQ_ENGINE == "auto" or REQ_ENGINE == "grouflon") and GROUFLON_DIR ~= "" and file_exists(GROUFLON_DIR .. "\\3rd_training.lua") then
  active_engine = "grouflon"
  active_dir = GROUFLON_DIR
  engine_script = GROUFLON_DIR .. "\\3rd_training.lua"
elseif (REQ_ENGINE == "auto" or REQ_ENGINE == "fbneo" or REQ_ENGINE == "fbneo_training") and FBNEO_TR_DIR ~= "" and file_exists(FBNEO_TR_DIR .. "\\fbneo-training-mode.lua") then
  active_engine = "fbneo_training"
  active_dir = FBNEO_TR_DIR
  engine_script = FBNEO_TR_DIR .. "\\fbneo-training-mode.lua"
end

-- Hook emu.registerbefore so we compose cleanly with whichever training script loads.
-- Note: Lua 5.1 cannot yield (emu.frameadvance) across a pcall() C boundary, and
-- fbneo-training-mode.lua calls emu.frameadvance() during top-level init. Therefore
-- register our master callback BEFORE loading engine_script, intercept subsequent
-- emu.registerbefore/registerstart calls to chain them, and load fbneo_training at top level.
local orig_reg_before = emu.registerbefore
local orig_reg_start = emu.registerstart
local engine_before_fn = nil
local engine_start_fn = nil

if active_dir ~= "" then
  install_engine_path_wrappers(active_dir)
end

-- Auto-select state machine
local auto_select_active = true
local ticks = 0
local boot_coins_ticks = 0
local p1_char_cooldown = 0
local p2_char_cooldown = 0
local p1_sa_cooldown = 0
local p2_sa_cooldown = 0
local cs_loaded_once = false
local match_frames_seen = 0
local MAX_AUTO_TICKS = 1500

local function finish_auto_select(reason)
  auto_select_active = false
  pcall(emu.speedmode, "normal")
  if VERIFY_OUT ~= "" then
    local p1_cid = memory.readword(ADDR_P1_BASE + OFF_CHAR_ID)
    local p2_cid = memory.readword(ADDR_P2_BASE + OFF_CHAR_ID)
    local p1_sa_actual = memory.readbyte(ADDR_P1_LOCKED_SA) + 1
    local p2_sa_actual = memory.readbyte(ADDR_P2_LOCKED_SA) + 1
    local in_m = check_in_match()
    local f = io.open(VERIFY_OUT, "w")
    if f then
      f:write("ok=" .. (in_m and "1" or "0") .. "\n")
      f:write("reason=" .. tostring(reason) .. "\n")
      f:write("engine=" .. tostring(active_engine) .. "\n")
      f:write("p1_char=" .. tostring(p1_cid) .. "\n")
      f:write("p2_char=" .. tostring(p2_cid) .. "\n")
      f:write("p1_sa=" .. tostring(p1_sa_actual) .. "\n")
      f:write("p2_sa=" .. tostring(p2_sa_actual) .. "\n")
      f:write("in_match=" .. (in_m and "1" or "0") .. "\n")
      f:write("ticks=" .. tostring(ticks) .. "\n")
      f:close()
    end
    os.exit(in_m and 0 or 1)
  end
end

local function step_player_select(inp, prefix, spec, target_sa, addr_row, addr_col, addr_sa, addr_st, char_cd, sa_cd)
  local st = memory.readbyte(addr_st)
  if char_cd > 0 then char_cd = char_cd - 1 end
  if sa_cd > 0 then sa_cd = sa_cd - 1 end

  if st == 2 then
    -- Character select cursor active
    memory.writebyte(addr_row, spec.row)
    memory.writebyte(addr_col, spec.col)
    if char_cd == 0 then
      inp[prefix .. " Weak Punch"] = true
      char_cd = 6
    end
  elseif st == 4 then
    -- Super Art select menu active (0=SA1, 1=SA2, 2=SA3)
    local cur_sa = memory.readbyte(addr_sa)
    local want_sa = target_sa - 1
    if sa_cd == 0 then
      if cur_sa ~= want_sa then
        inp[prefix .. " Down"] = true
        sa_cd = 4
      else
        inp[prefix .. " Weak Punch"] = true
        sa_cd = 6
      end
    end
  end
  return st, char_cd, sa_cd
end

local function auto_select_step()
  ticks = ticks + 1

  -- Load Grouflon character_select.fs on frame 1 when available (even in fallback if present!)
  if not cs_loaded_once then
    cs_loaded_once = true
    pcall(emu.speedmode, "turbo")
    if active_engine == "grouflon" and engine_start_fn then
      -- 3rd_training's on_start loads character_select.fs cleanly
      pcall(engine_start_fn)
    elseif GROUFLON_DIR ~= "" and file_exists(GROUFLON_DIR .. "\\data\\sfiii3nr1\\savestates\\character_select.fs") then
      local ss = savestate.create(GROUFLON_DIR .. "\\data\\sfiii3nr1\\savestates\\character_select.fs")
      pcall(savestate.load, ss)
    end
    return
  end

  -- Check if we reached live playable match!
  if check_in_match() then
    match_frames_seen = match_frames_seen + 1
    -- Wait 3 frames in-match so character & SA RAM settle cleanly before handing over
    if match_frames_seen >= 3 then
      finish_auto_select("in_match")
      return
    end
  else
    match_frames_seen = 0
  end

  if ticks >= MAX_AUTO_TICKS then
    finish_auto_select("timeout")
    return
  end

  local inp = empty_joypad()
  local p1_st = memory.readbyte(ADDR_P1_ST)
  local p2_st = memory.readbyte(ADDR_P2_ST)

  if p1_st == 0 or p2_st == 0 then
    -- Still booting ROM / attract mode (e.g. fbneo-training-mode without character_select.fs):
    -- pulse Coin + P1/P2 Start every few frames in turbo to reach 2P character select.
    boot_coins_ticks = boot_coins_ticks + 1
    pcall(emu.speedmode, "turbo")
    local phase = boot_coins_ticks % 16
    if phase == 1 or phase == 2 then
      inp["P1 Coin"] = true
      inp["P2 Coin"] = true
    elseif phase == 6 or phase == 7 then
      if p1_st == 0 then inp["P1 Start"] = true end
      if p2_st == 0 then inp["P2 Start"] = true end
    end
    joypad.set(inp)
    return
  end

  -- Select P1 first, then P2 (cleanly avoids any P1/P2 simultaneous cursor collision)
  if p1_st < 5 then
    p1_st, p1_char_cooldown, p1_sa_cooldown = step_player_select(
      inp, "P1", P1_SPEC, P1_SA,
      ADDR_P1_ROW, ADDR_P1_COL, ADDR_P1_SA, ADDR_P1_ST,
      p1_char_cooldown, p1_sa_cooldown
    )
  elseif p2_st < 5 then
    p2_st, p2_char_cooldown, p2_sa_cooldown = step_player_select(
      inp, "P2", P2_SPEC, P2_SA,
      ADDR_P2_ROW, ADDR_P2_COL, ADDR_P2_SA, ADDR_P2_ST,
      p2_char_cooldown, p2_sa_cooldown
    )
  end

  -- Keep turbo engaged throughout char select + VS screen until in_match
  pcall(emu.speedmode, "turbo")
  joypad.set(inp)
end

-- Register master callback FIRST so chained engine scripts never overwrite our hook
orig_reg_before(function()
  if engine_before_fn then
    pcall(engine_before_fn)
  end
  if auto_select_active then
    pcall(auto_select_step)
  end
end)

if engine_script ~= "" then
  emu.registerbefore = function(fn)
    engine_before_fn = fn
  end
  emu.registerstart = function(fn)
    engine_start_fn = fn
  end
  if active_engine == "fbneo_training" then
    -- fbneo-training-mode.lua calls emu.frameadvance() at top level, which cannot yield inside pcall()
    dofile(engine_script)
  else
    local ok_load, err_load = pcall(dofile, engine_script)
    if not ok_load then
      print("[FightcadeLab] Training script load warning: " .. tostring(err_load))
      active_engine = "standalone"
      engine_before_fn = nil
      engine_start_fn = nil
    end
  end
  emu.registerbefore = orig_reg_before
  emu.registerstart = orig_reg_start
end

if engine_start_fn and active_engine ~= "grouflon" then
  orig_reg_start(function()
    pcall(engine_start_fn)
  end)
end
