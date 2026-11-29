<p align="center">
  <img src="./src/fightcade_analysis/web/img/header-astro-lab.jpg" alt="Fightcade Lab: Astro City candy cabinet and lab flask" width="760" />
</p>

# Fightcade Lab

**A free, open-source Replay Studio, Matchup Notebook, and Instant Replay Takeover trainer for Fightcade**, starting with *Street Fighter III: 3rd Strike*.

📦 **[Download Windows Companion](https://github.com/blankasballs/fightcade-lab/releases)** · 🌐 **[fightcadelab.com](https://fightcadelab.com)** · 💬 **[Feedback & Issues](https://github.com/blankasballs/fightcade-lab/issues)** · ⚖️ **[AGPL-3.0](./LICENSE)**

> **Play** → **Review with hitboxes & inputs** → **Track Focus Goals & Playlists** → **Jump straight into Takeover**

---

## Why Fightcade Lab?

- **Frame-Accurate Replay Studio:** Scrub every round at 60fps in your browser at **[fightcadelab.com](https://fightcadelab.com)** with an interactive HP timeline, instant P1/P2 perspective flip, and toggleable hitboxes, inputs, sticks, and gauges.
- **Instant Replay Takeover & Labbed Answers:** Click **`▶ Practice`** on any moment to drop straight into FBNeo at that exact frame with slow-mo, 1-frame retry, and an in-game `Start` menu. Hit **`Save Attempt to Lab`** when you find an answer to save your successful rep right back into Replay Studio & Notes as a playable **Labbed Answer**.
- **Discord Clip Sharing & Frame-Pinned Coaching Replies:** Publish revocable unlisted clip links on `fightcadelab.com` with inline Discord video previews, toggleable hitboxes/inputs in the browser, privacy toggles (hide player names / separate public caption), and frame-pinned coaching replies.
- **Focus Goals, Matchup Notebook & Playlists:** Searchable notes and set takeaways synced across devices, up to 3 active Focuses, and curated Playlists you can review back-to-back.
- **Optional Mobile Replay Sync:** Stream full 60fps sets on your phone from anywhere using your own free personal cloud storage bucket (configured directly from **Status -> Mobile Replay Sync**), with rolling storage cap management so full matches stay off Fightcade Lab's servers.

---

## Safety, Privacy & Fightcade Stewardship

- **Never touches live netplay:** Zero DLL injection, zero live memory hooks, never modifies your stock Fightcade install, and never asks for your Fightcade password. All processing runs strictly **post-match** on finished replays.
- **Local-first & respectful of Fightcade:** Full replays and savestates stay on your PC by default. Single-pass capture streams each match at most once (`concurrency = 1`, built-in cooldowns and rate-limit backoff). **No arcade ROMs are bundled.**
- **Transparent open-source builds:** Released via public GitHub Actions builds under `AGPL-3.0-or-later` with `SHA256SUMS.txt` checksums. `fcadefbneo_fast.exe` ([`fightcade-fbneo-fast`](https://github.com/blankasballs/fightcade-fbneo-fast)) and `ffmpeg.exe` are bundled privately inside the Windows installer with clear license separation in [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md).

---

## Getting Started

### For Players (Windows Installer, No Terminal Required)

> **Requirements:** Windows 10/11 (64-bit) with Fightcade and your own `sfiii3nr1` (*3rd Strike*) ROM already installed.

1. Visit **[fightcadelab.com](https://fightcadelab.com)** and sign in with Discord.
2. Download and run **`FightcadeLabSetup-*.exe`** from **[GitHub Releases](https://github.com/blankasballs/fightcade-lab/releases)**.
   - *Windows SmartScreen note:* Open-source builds are currently unsigned while community traction grows, so Windows may show *"Windows protected your PC"* (**More info -> Run anyway**); every release is built reproducibly via public GitHub Actions with `SHA256SUMS.txt`.
3. The Companion starts quietly in your Windows system tray, pairs with `fightcadelab.com`, auto-detects your Fightcade folder and `sfiii3nr1` ROM, and automatically captures finished sets in the background (with 1-click verified in-app updates going forward).
4. *(Optional)* Click the top-right status pill on `fightcadelab.com` -> **Mobile Replay Sync** to link your own free cloud storage for full 60fps phone playback.
5. *(Optional)* Place [Grouflon's `3rd_training_lua`](https://github.com/Grouflon/3rd_training_lua) in your Fightcade FBNeo folder if you want **`Alt+5` Sandbox Training Mode** during Replay Takeover.

<details>
<summary><strong>Quick Controls Reference (Replay Takeover)</strong></summary>

- **During Replay Takeover:**
  - **`Select` (`Coin`)** or **`Alt+1`**: Instant 1-frame retry
  - **`Start`**: Open in-game Takeover menu (`Save Attempt to Lab`, Game Speed `25%-125%`, Slow-Mo Scope, Countdown delay, Auto-Loop, and P1/P2 Control Side)
  - **`Alt+2`**: Toggle Takeover vs. Watch Original
  - **`Alt+3`**: Toggle Auto-Loop
  - **`Alt+4`**: Swap P1 / P2 control side
  - **`Alt+5`**: Toggle Sandbox Training Mode *(optional: requires Grouflon `3rd_training_lua`)*
  - **`Alt+6` / `Alt+7` / `Alt+8`**: Decrease / increase / toggle slow-mo speed

</details>

---

### For Developers & Contributors

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# Start Fightcade Lab locally on http://127.0.0.1:8765/ (zero firewall prompt)
.\scripts\serve_reports.ps1

# Or run the Windows system tray Companion directly from source
.\.venv\Scripts\python.exe -m fightcade_analysis.tray_app

# Run test suite
.\.venv\Scripts\python.exe -m pytest -q
```

---

## Repository Overview

```text
src/fightcade_analysis/
  web/                   Zero-build responsive UI (Home, Matches, 2-Col Studio, Notes, Playlists, About)
  server.py              Local HTTP server (206 Range streaming, API, PNA/CORS bridge, auto-reload)
  tray_app.py            Windows System Tray Companion & browser pairing
  companion_bridge.py    Browser <-> Companion pairing tokens & stewardship config
  updater.py             SHA-256 verified 1-click in-app Companion updater
  round_renderer.py      Single-pass & offline per-round MP4 + overlay + .fs drill baker
  takeover.py            Instant <1s Replay Takeover launcher
  takeover_responses.py  Labbed Answer capture watcher & response clip exporter
  playlists.py           Unified Focus Goals (max 3 active) & Playlists
  annotations.py         Moment notes, ranges & set takeaways
  notes_hub.py           Centralized searchable matchup notebook
  share_export.py        4:3 share clip export, cloud publish & revocable link management
  byoc_r2.py             Optional personal cloud storage sync & rolling cap management
  cloud_sync.py          Bidirectional metadata sync across devices
  diagnostics.py         Redacted error-only diagnostics & crash log parser
  perspective.py         Single P1/P2 perspective projection boundary
lua/                     Lua 5.1 scripts for FBNeo capture, overlays & Replay Takeover
packaging/               Windows installer build pipeline (Nuitka + Inno Setup)
tests/                   Automated Python & JS unit/integration tests (pytest)
```

---

## Roadmap

- **Multi-Game Support:** Expanding beyond *3rd Strike* to *KOF 2002*, *Vampire Savior*, *Super Turbo*, and other Fightcade FBNeo classics.
- **Replay Takeover Dummy AI Handoff:** Optional CPU takeover after recorded opponent inputs finish during longer drills.
- **Deterministic Punish & Pattern Search:** Fast local search across your own replays for missed punishes and recurring setups.
- **Additional No-Card Cloud Storage Providers:** Optional Backblaze B2 & Tigris support alongside Cloudflare R2 for Mobile Replay Sync.

---

## Privacy & Error Diagnostics

Fightcade Lab is local-first: your replays, savestates, and study notes stay on your PC, and optional cloud sharing only uploads short clips you choose to share. To help catch crashes and bugs quickly, Fightcade Lab sends redacted error-only diagnostic reports by default with zero match, handle, or note tracking, and you can disable automatic error reports with one click in **Status -> Setup & Diagnostics**.

---

## License & Credits

- Licensed under **GNU AGPL-3.0-or-later** (see [LICENSE](./LICENSE)).
- See [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md) for full licensing boundaries and attributions.
- Built with deep appreciation for the **Fightcade** team, **FinalBurn Neo**, **Grouflon** ([`3rd_training_lua`](https://github.com/Grouflon/3rd_training_lua)), and **peon2 / contributors** ([`fbneo-training-mode`](https://github.com/peon2/fbneo-training-mode)).
