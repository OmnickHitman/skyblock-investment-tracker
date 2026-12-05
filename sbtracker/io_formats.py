"""The standard import format, plus exports (import-ready CSV, Excel, text summary).

The import format is deliberately plain so any spreadsheet — or an AI assistant given SPEC_TEXT —
can produce it."""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from .models import (Board, Investment, held_qty, market_value, new_id, realized_pl, status_of,
                     summarize_board, total_cost, total_pl, unrealized_pl)
from .util import fmt_coins, fmt_pct, fmt_qty, parse_coins

FORMAT_VERSION = 1
COLUMNS = ["item", "tag", "quantity", "cost_each", "total_cost", "bought_on",
           "sold_quantity", "sold_each", "sold_total", "sold_on", "notes"]
ALIASES = {
    "item": ["item", "name", "item_name"],
    "tag": ["tag", "item_tag", "id", "item_id", "price_tag"],
    "quantity": ["quantity", "qty", "count", "amount_bought"],
    "cost_each": ["cost_each", "cost_per", "cost_per_item", "price_each", "buy_price", "buy_price_each", "cost"],
    "total_cost": ["total_cost", "total_paid", "cost_total", "total_buy"],
    "bought_on": ["bought_on", "date", "buy_date", "purchase_date", "bought", "date_bought"],
    "sold_quantity": ["sold_quantity", "sold_qty", "qty_sold", "quantity_sold"],
    "sold_each": ["sold_each", "sold_price_each", "sell_price", "sale_price", "sold_price", "sell_price_each"],
    "sold_total": ["sold_total", "total_received", "sale_total", "sell_total"],
    "sold_on": ["sold_on", "sell_date", "sale_date", "date_sold"],
    "notes": ["notes", "note", "comment", "comments"],
}
UNIT_WORDS = {"coins": "coins", "coin": "coins", "thousands": "k", "k": "k", "millions": "m", "million": "m",
              "m": "m", "mil": "m", "billions": "b", "billion": "b", "b": "b"}

SPEC_TEXT = """\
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
"""

AI_PROMPT = """\
Convert my Skyblock investment spreadsheet (attached) into the import format below for the
Skyblock Investment Tracker app. Output ONLY the CSV text in one code block — no explanation.

Rules:
- Follow the format exactly. Keep every purchase as its own row; don't merge or drop rows.
- If my sheet uses shorthand like 12.5 meaning 12.5 million, either add the m suffix to every amount or set
  "# amounts: millions". Don't mix both for the same column.
- If a value isn't in my sheet, leave the cell empty. Don't invent costs, dates or tags.
- Ignore totals, summary or chart rows and any columns not listed in the format.

""" + SPEC_TEXT

TEMPLATE_CSV = "\n".join(SPEC_TEXT.split("EXAMPLE\n", 1)[1].strip().splitlines()) + "\n"


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
@dataclass
class Lot:
    line: int
    name: str
    tag: str
    tag_found: bool
    qty: float
    cost_each: float | None
    bought_on: str
    sale: dict | None
    notes: str

    def to_investment(self) -> Investment:
        return Investment(id=new_id(), name=self.name, tag=self.tag, qty=self.qty, cost_per=self.cost_each,
                          date=self.bought_on, notes=self.notes, sales=[self.sale] if self.sale else [])


@dataclass
class ImportResult:
    board_name: str = ""
    unit: str | None = None          # from '# amounts:' (None = not given)
    player: str = ""
    profile: str = ""
    lots: list = field(default_factory=list)
    errors: list = field(default_factory=list)    # rows that can't be imported
    warnings: list = field(default_factory=list)  # imported, but worth a look
    rows_seen: int = 0


def _norm_header(h) -> str:
    h = str(h or "").strip().lower().replace("﻿", "")
    h = re.sub(r"[\s\-/]+", "_", h)
    return re.sub(r"[^a-z0-9_]", "", h)


def _norm_name(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    return str(v).strip()


def _parse_date(text: str) -> str | None:
    t = text.strip()
    if not t:
        return ""
    t = t.split("T")[0].split(" ")[0]
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(t, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def read_rows(path: Path) -> list[list[str]]:
    """File -> list of rows (lists of strings). Supports .csv/.txt (any of , ; tab) and .xlsx."""
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        try:
            import openpyxl
        except ImportError as e:
            raise ValueError("Reading .xlsx needs the openpyxl package (pip install openpyxl). "
                             "Or save the sheet as CSV.") from e
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb.worksheets[0]
        rows = [[_cell(v) for v in row] for row in ws.iter_rows(values_only=True)]
        wb.close()
        return rows
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return rows_from_text(raw.decode(enc))
        except UnicodeDecodeError:
            continue
    raise ValueError("Couldn't read the file as text. Save it as UTF-8 CSV.")


def rows_from_text(text: str) -> list[list[str]]:
    text = text.lstrip("﻿")
    lines = text.splitlines()
    # strip a markdown code fence if someone pasted an AI answer as-is
    lines = ["" if ln.strip().startswith("```") else ln for ln in lines]
    body = [ln for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]
    delim = ","
    if body:
        head = body[0]
        counts = {d: head.count(d) for d in (",", ";", "\t", "|")}
        best = max(counts, key=counts.get)
        if counts[best] > 0:
            delim = best
    rows = []
    for ln in lines:
        if ln.lstrip().startswith("#"):
            rows.append([ln.strip()])
        else:
            rows.extend(csv.reader([ln], delimiter=delim, skipinitialspace=True))
    return rows


def parse_rows(rows: list[list[str]], unit_override: str | None = None, catalog=None) -> ImportResult:
    res = ImportResult()
    header = None
    col: dict[str, int] = {}
    data_rows = []
    for n, row in enumerate(rows, start=1):
        cells = [_cell(c) for c in row]
        if not any(cells):
            continue
        first = cells[0]
        if first.startswith("#"):
            m = re.match(r"#\s*([a-zA-Z_ ]+?)\s*[:=]\s*(.*)$", first if len(cells) == 1 else ",".join(cells))
            if m:
                key, val = m.group(1).strip().lower(), m.group(2).strip().strip(",")
                if key in ("board", "board_name", "name"):
                    res.board_name = val
                elif key in ("amounts", "amount", "units", "unit"):
                    u = UNIT_WORDS.get(val.lower().strip())
                    if u:
                        res.unit = u
                    else:
                        res.warnings.append(f"Line {n}: unknown amounts setting “{val}” — using coins.")
                elif key == "player":
                    res.player = val
                elif key == "profile":
                    res.profile = val
            continue
        if header is None:
            header = [_norm_header(c) for c in cells]
            for canon, names in ALIASES.items():
                for idx, h in enumerate(header):
                    if h in names and canon not in col:
                        col[canon] = idx
            if "item" not in col:
                res.errors.append(f"Line {n}: the header row needs an “item” column. Found: {', '.join(cells)}")
                return res
            unknown = [h for h in header if h and not any(h in v for v in ALIASES.values())]
            if unknown:
                res.warnings.append(f"Ignored column(s): {', '.join(unknown)}")
            continue
        data_rows.append((n, cells))

    if header is None:
        res.errors.append("No header row found. The first non-# line must list the column names.")
        return res

    unit = unit_override or res.unit or "coins"
    name_index = {}
    if catalog is not None:
        for name, tag, _ in catalog.items:
            name_index.setdefault(_norm_name(name), tag)

    def get(cells, key):
        i = col.get(key)
        return cells[i].strip() if i is not None and i < len(cells) else ""

    def amount(cells, key, n, what):
        t = get(cells, key)
        if not t:
            return None
        try:
            return parse_coins(t, unit)
        except ValueError:
            raise ValueError(f"Line {n}: {what} “{t}” isn't a number (use 12.5m, 250k, 1.2b or plain digits).")

    for n, cells in data_rows:
        res.rows_seen += 1
        name = get(cells, "item")
        if not name:
            res.errors.append(f"Line {n}: no item name — row skipped.")
            continue
        if name.lower() in ("total", "totals", "sum", "grand total"):
            res.warnings.append(f"Line {n}: skipped a totals row.")
            continue
        try:
            qtext = get(cells, "quantity") or "1"
            qty = float(qtext.replace(",", ""))
            if qty <= 0:
                raise ValueError
            if "quantity" in col and not get(cells, "quantity"):
                res.warnings.append(f"Line {n} ({name}): no quantity — assumed 1.")
        except ValueError:
            res.errors.append(f"Line {n} ({name}): quantity “{get(cells, 'quantity')}” must be a number above 0.")
            continue
        try:
            each, total = amount(cells, "cost_each", n, "cost_each"), amount(cells, "total_cost", n, "total_cost")
            sold_each, sold_total = amount(cells, "sold_each", n, "sold_each"), amount(cells, "sold_total", n,
                                                                                         "sold_total")
        except ValueError as e:
            res.errors.append(str(e))
            continue
        cost = each if each is not None else (total / qty if total is not None else None)
        if each is not None and total is not None and abs(each * qty - total) > max(1.0, total * 0.001):
            res.warnings.append(f"Line {n} ({name}): cost_each × quantity doesn't match total_cost — used cost_each.")

        bought = _parse_date(get(cells, "bought_on"))
        if bought is None:
            res.warnings.append(f"Line {n} ({name}): bought_on “{get(cells, 'bought_on')}” isn't YYYY-MM-DD — left empty.")
            bought = ""

        sale = None
        sq_text = get(cells, "sold_quantity")
        if sq_text or sold_each is not None or sold_total is not None:
            try:
                sq = float(sq_text.replace(",", "")) if sq_text else qty
            except ValueError:
                res.errors.append(f"Line {n} ({name}): sold_quantity “{sq_text}” must be a number.")
                continue
            if sq > qty:
                res.errors.append(f"Line {n} ({name}): sold_quantity ({fmt_qty(sq)}) is more than quantity "
                                  f"({fmt_qty(qty)}). Split the row or fix the numbers.")
                continue
            if sq > 0:
                price = sold_each if sold_each is not None else (sold_total / sq if sold_total is not None else None)
                if price is None:
                    res.errors.append(f"Line {n} ({name}): sold_quantity is set but there's no sold_each or "
                                      "sold_total.")
                    continue
                if not sq_text:
                    res.warnings.append(f"Line {n} ({name}): no sold_quantity — assumed all {fmt_qty(qty)} sold.")
                sold_on = _parse_date(get(cells, "sold_on"))
                if sold_on is None:
                    res.warnings.append(f"Line {n} ({name}): sold_on isn't YYYY-MM-DD — left empty.")
                    sold_on = ""
                sale = {"qty": sq, "price": price, "date": sold_on}

        tag_given = get(cells, "tag").upper().replace(" ", "_")
        found = name_index.get(_norm_name(name))
        if tag_given:
            tag, tag_found = tag_given, True
        elif found:
            tag, tag_found = found, True
        else:
            tag = re.sub(r"[^A-Z0-9_]", "", name.upper().replace(" ", "_"))
            tag_found = catalog is None or not catalog.items
            if not tag_found:
                res.warnings.append(f"Line {n}: couldn't find “{name}” in the item list — guessed the tag {tag}. "
                                    "Edit it later if prices don't load.")
        res.lots.append(Lot(line=n, name=name, tag=tag, tag_found=tag_found, qty=qty, cost_each=cost,
                            bought_on=bought, sale=sale, notes=get(cells, "notes")))
    return res


def group_lots(lots: list[Lot], combine: bool = True) -> list[Investment]:
    """Rows -> investments. With combine, rows describing the same purchase (same item, tag, cost,
    date and notes — how split sales are written) become one investment with several sales."""
    if not combine:
        return [lot.to_investment() for lot in lots]
    out: dict[tuple, Investment] = {}
    for lot in lots:
        key = (lot.name.lower(), lot.tag, lot.cost_each, lot.bought_on, lot.notes)
        inv = out.get(key)
        if inv is None:
            out[key] = lot.to_investment()
        else:
            inv.qty += lot.qty
            if lot.sale:
                inv.sales.append(lot.sale)
    return list(out.values())


def parse_text(text: str, unit_override: str | None = None, catalog=None) -> ImportResult:
    return parse_rows(rows_from_text(text), unit_override, catalog)


# ---------------------------------------------------------------------------
# Exports
# ---------------------------------------------------------------------------
def _num(v: float | None) -> str:
    if v is None:
        return ""
    return f"{v:.2f}".rstrip("0").rstrip(".")


def import_csv_text(board: Board) -> str:
    """The board in the import format (round-trips through the importer)."""
    out = io.StringIO()
    out.write(f"# Skyblock Investment Tracker import format v{FORMAT_VERSION}\n")
    out.write(f"# board: {board.name}\n# amounts: coins\n")
    if board.player_name:
        out.write(f"# player: {board.player_name}\n")
    if board.profile_name:
        out.write(f"# profile: {board.profile_name}\n")
    w = csv.writer(out, lineterminator="\n")
    w.writerow(COLUMNS)
    for i in board.investments:
        base = [i.name, i.tag]
        remaining = i.qty
        for s in i.sales:  # one row per sale batch, then one for what's still held
            w.writerow(base + [_num(s["qty"]), _num(i.cost_per), "", i.date, _num(s["qty"]), _num(s["price"]), "",
                               s.get("date", ""), i.notes])
            remaining -= s["qty"]
        if remaining > 0 or not i.sales:
            w.writerow(base + [_num(remaining), _num(i.cost_per), "", i.date, "", "", "", "", i.notes])
    return out.getvalue()


def write_import_csv(board: Board, path: Path):
    path.write_text(import_csv_text(board), "utf-8-sig")  # BOM so Excel opens it as UTF-8


def write_xlsx(board: Board, path: Path, tax: float):
    try:
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError as e:
        raise ValueError("Excel export needs the openpyxl package: pip install openpyxl") from e
    wb = openpyxl.Workbook()
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="2C2843")
    coins, pct = '#,##0;[Red]-#,##0', '0.0%;[Red]-0.0%'

    def sheet(ws, headers, rows, formats, widths):
        ws.append(headers)
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=c)
            cell.font, cell.fill = head_font, head_fill
            cell.alignment = Alignment(vertical="center")
        for r in rows:
            ws.append(r)
        for c, fmt in formats.items():
            for row in ws.iter_rows(min_row=2, min_col=c, max_col=c):
                row[0].number_format = fmt
        for c, wdt in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(c)].width = wdt
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

    ws = wb.active
    ws.title = "Investments"
    rows = []
    for i in board.investments:
        tot, inv_total = total_pl(i, tax), total_cost(i)
        rows.append([i.name, i.tag, i.qty, held_qty(i), i.cost_per, inv_total, i.price, market_value(i),
                     unrealized_pl(i, tax), realized_pl(i, tax), tot,
                     (tot / inv_total) if (tot is not None and inv_total) else None, i.volume, status_of(i),
                     i.date, i.source, i.notes])
    sheet(ws, ["Item", "Tag", "Bought", "Held", "Cost each", "Invested", "Price now", "Value", "Unrealized",
               "Realized", "Total P/L", "ROI", "Sales/day", "Status", "Bought on", "From", "Notes"], rows,
          {5: coins, 6: coins, 7: coins, 8: coins, 9: coins, 10: coins, 11: coins, 12: pct, 13: '0.0'},
          [30, 26, 8, 8, 14, 14, 14, 14, 14, 14, 14, 9, 10, 10, 12, 18, 30])

    ws2 = wb.create_sheet("Sales")
    srows = [[i.name, s["qty"], s["price"], s["qty"] * s["price"], s.get("date", ""),
              (s["qty"] * (s["price"] * (1 - tax) - i.cost_per)) if i.cost_per is not None else None]
             for i in board.investments for s in i.sales]
    sheet(ws2, ["Item", "Quantity", "Price each", "Received", "Sold on", "Profit"], srows,
          {3: coins, 4: coins, 6: coins}, [30, 10, 14, 14, 12, 14])

    ws3 = wb.create_sheet("Summary")
    s = summarize_board(board, tax)
    for k, v in [("Board", board.name), ("Exported", datetime.now().strftime("%Y-%m-%d %H:%M")),
                 ("Board value", s["value"]), ("Total invested", s["invested"]), ("Unrealized", s["unreal"]),
                 ("Realized", s["real"]), ("Total profit", s["total"]),
                 ("Return", (s["roi"] / 100) if s["roi"] is not None else None)]:
        ws3.append([k, v])
    for r in range(3, 8):
        ws3.cell(row=r, column=2).number_format = coins
    ws3.cell(row=8, column=2).number_format = pct
    ws3.column_dimensions["A"].width, ws3.column_dimensions["B"].width = 16, 22
    for r in range(1, 9):
        ws3.cell(row=r, column=1).font = Font(bold=True)
    wb.save(path)


def summary_text(board: Board, tax: float) -> str:
    s = summarize_board(board, tax)
    lines = [board.name, f"{board.subtitle} · exported {datetime.now():%d %b %Y, %H:%M}", "",
             f"Board value   {fmt_coins(s['value'])}",
             f"Invested      {fmt_coins(s['invested'])}",
             f"Total profit  {fmt_coins(s['total'], True)} ({fmt_pct(s['roi'])})",
             f"  unrealized  {fmt_coins(s['unreal'], True)}",
             f"  realized    {fmt_coins(s['real'], True)}", ""]
    width = max([len(i.name) for i in board.investments] + [4])
    lines.append(f"{'Item':<{width}}  {'Held':>9}  {'Cost ea.':>9}  {'Now':>9}  {'P/L':>10}  {'ROI':>8}")
    for i in sorted(board.investments, key=lambda x: -(total_pl(x, tax) or 0)):
        tot, inv_total = total_pl(i, tax), total_cost(i)
        roi = (tot / inv_total * 100) if (tot is not None and inv_total) else None
        lines.append(f"{i.name:<{width}}  {fmt_qty(held_qty(i)) + '/' + fmt_qty(i.qty):>9}  "
                     f"{fmt_coins(i.cost_per):>9}  {fmt_coins(i.price):>9}  "
                     f"{(fmt_coins(tot, True) if tot is not None else '—'):>10}  {fmt_pct(roi):>8}")
    lines += ["", "Prices from SkyCofl (sky.coflnet.com)."]
    return "\n".join(lines) + "\n"


def safe_filename(name: str) -> str:
    return "".join(ch for ch in name if ch.isalnum() or ch in " -_").strip() or "board"


def backup_all(boards: list[Board], folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    out, used = [], set()
    for b in boards:
        base = safe_filename(b.name)
        name, k = base, 2
        while name.lower() in used:
            name, k = f"{base} {k}", k + 1
        used.add(name.lower())
        p = folder / f"{name}.csv"
        write_import_csv(b, p)
        out.append(p)
    return out
