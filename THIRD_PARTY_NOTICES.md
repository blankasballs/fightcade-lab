# Third-Party Notices & Licensing Boundaries

**Fightcade Lab** (`fightcade-analysis`) is licensed under **GNU AGPL-3.0-or-later** (see `LICENSE`).

This document clarifies our strict licensing boundaries and credits the open-source and community projects Fightcade Lab interacts with or depends upon.

---

## 1. Strictly Excluded / Never Bundled Components

Fightcade Lab's repository and Windows Companion installer **never** bundle, vendor, or redistribute any of the following:

1. **Arcade ROMs / BIOS files:** Users supply their own legally owned arcade ROMs inside their existing local Fightcade installation. Fightcade Lab never hosts, distributes, or streams ROM data.
2. **Stock Fightcade `fcadefbneo.exe`:** Never bundled or modified; Fightcade Lab reads your existing Fightcade install read-only and never overwrites files in your Fightcade folder.
3. **Grouflon's `3rd_training_lua`** (*All Rights Reserved*): Never vendored or modified in this repository. Fightcade Lab includes its own clean native 3rd Strike hitbox overlay and Takeover `Start` menu (`lua/sfiii3nr1_overlay.lua` and `lua/replay_takeover.lua`).

---

## 2. Privately Bundled External CLI Tools (Windows Companion Installer)

To eliminate manual setup steps without touching system `PATH` or your Fightcade folder, the Windows Companion installer bundles two verified external binaries privately inside `{app}` alongside their verbatim upstream licenses:

1. **`bin/fcadefbneo_fast.exe` (FBNeo Engine Fork, FBNeo Non-Commercial License):**
   - Maintained in a separate public repository: `https://github.com/blankasballs/fightcade-fbneo-fast`
   - Built strictly under the upstream FinalBurn Neo `src/license.txt` terms (non-commercial, zero donation links). Verbatim license included at `bin/fcadefbneo_fast_license.txt`.
2. **`tools/ffmpeg.exe` (FFmpeg Release Essentials, GPL-3.0):**
   - Upstream source: `https://ffmpeg.org/` (Windows builds by `https://www.gyan.dev/ffmpeg/builds/`, SHA-256 verified at installer build time).
   - Verbatim license included at `tools/FFMPEG_LICENSE.txt`.

---

## 3. Credits & Upstream Inspirations

- **Fightcade** (`fightcade.com`) & **fightcade-fbneo**: GGPO rollback netplay, public replay streaming, and FBNeo Lua bindings.
- **Grouflon (`3rd_training_lua`)**: Community reference for *Street Fighter III: 3rd Strike* memory layouts, hitbox presentation, and training mode design.
- **fbneo-training-mode**: Community reference for FBNeo RAM maps and Lua 5.1 training scripts.
- **Python Ecosystem:** `numpy` (BSD-3-Clause), `pandas` (BSD-3-Clause), `pyarrow` (Apache-2.0), `requests` (Apache-2.0), `pytest` (MIT).
