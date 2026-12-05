"""Model-backed investments table.

The old table rebuilt every cell (with auto-fitting columns) on each edit, which grew with the square
of the number of rows. This model computes cells on demand, updates single rows, and sizes columns
once per reset — so edits stay instant on large boards."""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QBrush, QColor

from . import theme
from .models import (Investment, held_qty, market_value, realized_pl, status_of, total_cost, total_pl,
                     unrealized_pl)
from .util import exact_coins, fmt_coins, fmt_pct, fmt_qty, looks_like_wrong_unit, parse_coins, tone

COLS = ["Item", "Held", "Cost ea.", "Invested", "Now", "Value", "Unrealized", "Realized", "Total P/L",
        "ROI", "Vol/day", "Status", "Bought"]
C_ITEM, C_HELD, C_COST, C_INV, C_NOW, C_VAL, C_UNREAL, C_REAL, C_TOTAL, C_ROI, C_VOL, C_STATUS, C_DATE = range(13)
SORT_ROLE = Qt.ItemDataRole.UserRole
ID_ROLE = Qt.ItemDataRole.UserRole + 1
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
STATUS_COLORS = {"Holding": theme.BLUE, "Partial": theme.AMBER, "Sold": theme.FAINT}


class InvestmentModel(QAbstractTableModel):
    edited = Signal(object)         # Investment changed by an inline edit
    edit_failed = Signal(str)

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.rows: list[Investment] = []
        self._brushes: dict[str, QBrush] = {}

    # ---- loading -----------------------------------------------------------
    def set_rows(self, rows: list[Investment]):
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()

    def add_rows(self, invs: list[Investment]):
        if not invs:
            return
        n = len(self.rows)
        self.beginInsertRows(QModelIndex(), n, n + len(invs) - 1)
        self.rows.extend(invs)
        self.endInsertRows()

    def remove_rows(self, invs: list[Investment]):
        for inv in invs:
            try:
                r = self.rows.index(inv)
            except ValueError:
                continue
            self.beginRemoveRows(QModelIndex(), r, r)
            del self.rows[r]
            self.endRemoveRows()

    def refresh_all(self):
        """Values changed (prices/tax) but rows didn't: repaint without resetting selection."""
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, len(COLS) - 1))

    def refresh_inv(self, inv: Investment):
        try:
            r = self.rows.index(inv)
        except ValueError:
            return
        self.dataChanged.emit(self.index(r, 0), self.index(r, len(COLS) - 1))

    # ---- Qt model API ------------------------------------------------------
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return COLS[section]
            if role == Qt.ItemDataRole.ToolTipRole and section == C_COST:
                return "Double-click a cost to edit it right here"
        return None

    def flags(self, index):
        f = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if index.column() in (C_COST, C_DATE):
            f |= Qt.ItemFlag.ItemIsEditable
        return f

    def _brush(self, color: str) -> QBrush:
        b = self._brushes.get(color)
        if b is None:
            b = self._brushes[color] = QBrush(QColor(color))
        return b

    def _cell(self, i: Investment, c: int):
        """-> (text, sort key, color or None)"""
        tax = self.ctx.store.tax
        if c == C_ITEM:
            return i.name, i.name.lower(), theme.rarity_color(i.rarity) if i.rarity else None
        if c == C_HELD:
            return f"{fmt_qty(held_qty(i))} / {fmt_qty(i.qty)}", held_qty(i), None
        if c == C_COST:
            if i.cost_per is None:
                return "Add cost", None, theme.AMBER
            warn = looks_like_wrong_unit(i.cost_per, i.price)
            return fmt_coins(i.cost_per) + ("  ⚠" if warn else ""), i.cost_per, theme.AMBER if warn else None
        if c == C_INV:
            v = total_cost(i)
            return fmt_coins(v), v, None
        if c == C_NOW:
            return fmt_coins(i.price), i.price, None
        if c == C_VAL:
            v = market_value(i)
            return fmt_coins(v), v, None
        if c in (C_UNREAL, C_REAL, C_TOTAL):
            v = {C_UNREAL: unrealized_pl, C_REAL: realized_pl, C_TOTAL: total_pl}[c](i, tax)
            return (fmt_coins(v, True) if v is not None else "—"), v, theme.tone_color(tone(v)) if v else None
        if c == C_ROI:
            tot, inv_total = total_pl(i, tax), total_cost(i)
            roi = (tot / inv_total * 100) if (tot is not None and inv_total) else None
            return fmt_pct(roi), roi, theme.tone_color(tone(roi)) if roi else None
        if c == C_VOL:
            return (fmt_coins(i.volume) if i.volume is not None else "—"), i.volume, None
        if c == C_STATUS:
            st = status_of(i)
            return st, st, STATUS_COLORS[st]
        if c == C_DATE:
            return i.date or "—", i.date or "", theme.MUTED
        return "", None, None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        i = self.rows[index.row()]
        c = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return self._cell(i, c)[0]
        if role == SORT_ROLE:
            return self._cell(i, c)[1]
        if role == Qt.ItemDataRole.ForegroundRole:
            color = self._cell(i, c)[2]
            return self._brush(color) if color else None
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return LEFT if c in (C_ITEM, C_STATUS, C_DATE) else RIGHT
        if role == Qt.ItemDataRole.EditRole:
            if c == C_COST:
                return "" if i.cost_per is None else exact_coins(i.cost_per)
            if c == C_DATE:
                return i.date
        if role == ID_ROLE:
            return i.id
        if role == Qt.ItemDataRole.ToolTipRole:
            if c == C_ITEM:
                tip = [f"Price tag: {i.tag}"]
                if i.source:
                    tip.append(f"From: {i.source}")
                if i.notes:
                    tip.append(i.notes)
                return "\n".join(tip)
            if c == C_COST:
                if i.cost_per is not None and looks_like_wrong_unit(i.cost_per, i.price):
                    return (f"Only {exact_coins(i.cost_per)} coins each — did you mean millions? "
                            "Use Board options → Fix cost units to correct several at once.")
                return "Double-click to edit. Type 12.5m, 250k, 1.2b — or a plain number in your chosen unit."
            if c == C_NOW and i.updated:
                return f"Updated {i.updated}"
        return None

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        if role != Qt.ItemDataRole.EditRole or not index.isValid():
            return False
        i = self.rows[index.row()]
        text = str(value).strip()
        if index.column() == C_COST:
            if not text:
                i.cost_per = None
            else:
                try:
                    i.cost_per = parse_coins(text, self.ctx.store.settings.get("plain_unit", "coins"))
                except ValueError:
                    self.edit_failed.emit(f"“{text}” isn't a valid amount. Try 12.5m, 250k or 1.2b.")
                    return False
        elif index.column() == C_DATE:
            if text in ("", "—"):
                i.date = ""
            else:
                try:
                    i.date = date.fromisoformat(text).isoformat()
                except ValueError:
                    self.edit_failed.emit("Dates look like 2026-12-05 (year-month-day).")
                    return False
        else:
            return False
        self.refresh_inv(i)
        self.edited.emit(i)
        return True


class InvestmentFilter(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.text = ""
        self.status = "All"
        self.setSortRole(SORT_ROLE)

    def set_filter(self, text: str, status: str):
        self.text, self.status = text.strip().lower(), status
        self.invalidateRowsFilter()

    def filterAcceptsRow(self, row, parent):
        i = self.sourceModel().rows[row]
        if self.text and self.text not in f"{i.name} {i.tag} {i.notes} {i.source}".lower():
            return False
        if self.status == "Missing cost":
            return i.cost_per is None
        if self.status == "Check units":
            return looks_like_wrong_unit(i.cost_per, i.price)
        return self.status == "All" or status_of(i) == self.status

    def lessThan(self, left, right):
        a, b = left.data(SORT_ROLE), right.data(SORT_ROLE)
        if a is None or b is None:
            return a is None and b is not None
        try:
            return a < b
        except TypeError:
            return str(a) < str(b)
