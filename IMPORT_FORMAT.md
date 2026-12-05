# Import format

This is the exact text shown on the app's **How to import your sheets** page (start screen → Bring your existing sheet). Give it, plus your spreadsheet, to any AI assistant to convert an old sheet, or write the file by hand.

```text
SKYBLOCK INVESTMENT TRACKER — IMPORT FORMAT (version 1)

One file = one board. Save it as plain text CSV (.csv or .txt, UTF-8). An .xlsx with the same
columns on its first sheet also works.

1) OPTIONAL SETTINGS LINES at the very top, each starting with #
   # board: <board name>
   # amounts: coins | thousands | millions | billions
       What a plain number such as 12.5 means. Default: coins.
       Numbers that carry their own suffix (250k, 12.5m, 1.2b) are always read as written.
   # player: <Minecraft username>      (optional — links the board to a player)
   # profile: <Skyblock profile name>  (optional, e.g. Mango)

2) ONE HEADER ROW with these column names (lower case, any order). Only item and quantity are required;
   leave any other column out or leave its cells empty.
   item           Item name as it appears in Skyblock, e.g. Hyperion
   tag            Hypixel/SkyCofl item ID, e.g. HYPERION. Optional — if empty the app finds it from the name.
   quantity       How many were bought in this purchase (a number of 1 or more).
   cost_each      Coins paid per item.
   total_cost     Coins paid for the whole purchase. Give cost_each OR total_cost.
                  Leave both empty if unknown — the app marks the item "Add cost".
   bought_on      Purchase date as YYYY-MM-DD, e.g. 2026-11-30.
   sold_quantity  How many from this purchase were sold.
   sold_each      Coins received per item sold.
   sold_total     Coins received for all items sold in this row. Give sold_each OR sold_total.
   sold_on        Sale date as YYYY-MM-DD.
   notes          Any text.

3) ONE ROW PER PURCHASE
   - The same item bought at different times or prices = separate rows. Never merge them.
   - Each row can record one sale. If one purchase was sold in several batches at different prices,
     split it into several rows with the same cost_each and bought_on (one row per batch, plus one row
     for what's still held). Rows with the same item, tag, cost_each, bought_on and notes are joined
     back into one purchase on import.
   - Amounts: digits with an optional k / m / b suffix (250k, 12.5m, 1.2b) or plain numbers read in the
     unit set by "# amounts:". No coin symbols, no spaces inside numbers, no thousands separators.
   - Put text that contains a comma inside double quotes, e.g. "Hyperion, 5 stars".
   - Don't add totals rows, blank spacer rows or extra columns.

EXAMPLE
# board: Skin flips
# amounts: millions
item,tag,quantity,cost_each,total_cost,bought_on,sold_quantity,sold_each,sold_total,sold_on,notes
Hyperion,HYPERION,1,905,,2026-11-12,,,,,
Paladin Mineral Helmet Skin,,4,38,,2026-11-20,2,55,,2026-12-01,bought from AH
Paladin Mineral Helmet Skin,,2,41.5,,2026-11-25,,,,,second batch
Wither Catalyst,WITHER_CATALYST,64,,121.6,2026-11-02,,,,,
Necron's Handle,,1,,,,,,,,cost unknown
```

A ready-made template lives at [`examples/board-template.csv`](examples/board-template.csv).

Exported boards (Export → Import-ready CSV, or Settings → Back up all boards) use this same format, so they can be imported again on any computer.
