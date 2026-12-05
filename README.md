# Skyblock Investment Tracker

A desktop app (Python + PySide6) for tracking Hypixel Skyblock investments: what you paid,
what it's worth today, and what you've made. Prices come from the free
[SkyCofl](https://sky.coflnet.com/data) price history.

## Features
- **Boards** — separate portfolios for each profile, alt or strategy. Favorite the ones you use most;
  they appear on the start screen.
- **Start a board blank or from a player** — enter a username or UUID, pick a Skyblock profile, then tick
  items from the inventory, ender chest, backpacks and personal vault. You only fill in what you paid.
- **Cost per item or total cost** when adding anything.
- **Dashboard** — value, invested, unrealized / realized profit, return, profit-by-item, allocation and
  value-over-time charts.
- **Import your old sheets** — a documented, plain CSV format ([IMPORT_FORMAT.md](IMPORT_FORMAT.md)); the
  app can copy ready-made instructions for ChatGPT/Gemini so they convert your spreadsheet for you. Import a
  file or paste the text, preview it, fix problems, then import as a new board or into an existing one.
- **Export** a board as an import-ready CSV (backup / move PCs), an Excel workbook or a text summary; back up
  every board at once from Settings.
- **Units that can't trip you up** — pick coins / k / M / B next to any amount (or set the default in Settings),
  see the exact number as you type, get warned when a cost looks like a missing M, and fix many at once with
  Board options → Fix cost units.
- **Fast table** — inline editing of costs and dates, multi-select, right-click menu, "bought more of this",
  delete with Undo, keyboard shortcuts (Del, Enter, F2, Ctrl+D, Ctrl+N, Ctrl+F, F5).
- **Record sales** (partial sales supported).
- **Hypixel API safety** — see below.
- **First-launch tour**, replayable from the start screen or Settings.

## Run it
```
pip install -r requirements.txt
python run.py
```
Python 3.10+.

## Hypixel API key and rate limiting
The key is only needed for importing from a player's storage, and it is saved locally (never in this repo).
The app protects your key:
- At most **50 requests per clock minute**. When the budget is used up, requests are refused (not sent)
  until the next minute and you get a notice saying how long to wait.
- Every Hypixel response's `RateLimit-Remaining` / `RateLimit-Reset` headers are checked; if the key is
  nearly exhausted (for example another app uses the same key) or Hypixel returns 429, everything pauses
  until Hypixel's window resets.
- The counter is saved to disk, so restarting the app doesn't reset it.
- Player profiles are cached for 3 minutes, so going back and forth in the wizard doesn't re-request them.
- A live meter on the start screen and in Settings shows this minute's usage.

Importing a player costs 1 Hypixel request (the username lookup uses Mojang, which doesn't count).
SkyCofl requests are sent one at a time and kept under their published limits.

## Data
Boards, settings and your key live in `%APPDATA%\SkyblockTracker\` on Windows
(`~/.local/share/SkyblockTracker/` elsewhere). Data from version 1 is migrated automatically into a board
called "My investments".

## Project layout
```
run.py                  entry point
sbtracker/
  app.py                main window, navigation, tutorial steps
  models.py             boards, investments, calculations, storage + migration
  net.py                HTTP helper, Hypixel budget, SkyCofl limiter
  hypixel.py            Mojang lookup, profiles, storage parsing, price-tag mapping
  nbt.py                reader for Hypixel's inventory data
  coflnet.py            prices and the searchable item catalog
  io_formats.py         import format (spec + parser) and exports
  importer.py           import dialog, fix-cost-units dialog
  table.py              model behind the investments table
  wizard.py             new board / add from player storage
  dialogs.py            add/edit investment, record sale
  pages/                start screen, all boards, board view, settings
  tutorial.py           first-launch tour
tests/test_core.py      python tests/test_core.py
```

## Building an installer (optional)
`build.bat` packages the app with PyInstaller and, if Inno Setup 6 is installed, builds
`installer\SkyblockTracker-Setup.exe`.

Prices provided by SkyCofl. Not affiliated with Hypixel or Mojang.
