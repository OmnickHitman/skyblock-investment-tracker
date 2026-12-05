# Skyblock Investment Tracker

Desktop app (PySide6) for tracking Hypixel Skyblock auction-house investments.
Prices come from the free SkyCofl / Coflnet API (no Hypixel API key needed).

## Run
    pip install -r requirements.txt
    python skyblock_tracker.py

## Build an .exe (optional)
    pip install pyinstaller
    pyinstaller --noconsole --onefile --name SkyblockTracker skyblock_tracker.py

## Using it
- **Add investment**: search an item (Coflnet database), enter quantity + cost each (accepts 45m, 1.2b, 250k), date, notes.
- **Record sale**: select a row, click "Record sale" (qty, sold-for price, date). Partial sales are supported.
- **Refresh prices**: pulls price history from Coflnet and values your items by the window/method in Settings.
- **Edit**: double-click a row (you can also delete individual sales there).
- Data is stored locally in `%APPDATA%\SkyblockTracker\data.json` (or `~/.local/share/SkyblockTracker/`).

Prices provided by SkyCofl - https://sky.coflnet.com/data
