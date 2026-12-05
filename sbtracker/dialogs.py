"""Add/edit investment and record-sale dialogs."""
from __future__ import annotations

import math

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDateEdit, QDialog, QFormLayout, QHBoxLayout, QHeaderView,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from . import coflnet, theme
from .models import Investment, sold_qty
from .util import (UNIT_LABELS, UNITS, exact_coins, fmt_coins, fmt_pct, fmt_qty, looks_like_wrong_unit,
                   parse_coins, raw_coins, tone)
from .widgets import Segmented, button, label, run_task

APP = "Skyblock Investment Tracker"


def suffixed(v: float | None) -> str:
    """12500000 -> '12.5m' (unambiguous whatever unit is selected)."""
    if v is None:
        return ""
    for div, suf in ((1e9, "b"), (1e6, "m"), (1e3, "k")):
        if abs(v) >= div:
            return f"{v / div:.6f}".rstrip("0").rstrip(".") + suf
    return raw_coins(v) + " coins" if v else "0"


def best_unit(value: float, reference: float | None) -> str:
    """Which unit would turn the typed plain number into something near the market price."""
    if not reference:
        return "m"
    return min(("k", "m", "b"), key=lambda u: abs(math.log10(max(value * UNITS[u], 1)) - math.log10(reference)))


class CostInput:
    """Amount box with a 'per item / total' toggle and a unit selector (coins, k, M, B).

    A plain number like 12.5 is read in the selected unit; a suffix (12.5m) always wins. The hint shows
    the exact amount, and warns when it looks like the unit was forgotten."""

    def __init__(self, ctx, qty_getter, reference=None, labels=("Cost each", "Total cost")):
        self.ctx = ctx
        self.qty_getter = qty_getter
        self.reference = reference or (lambda: None)
        self.mode = Segmented([(labels[0], None), (labels[1], None)])
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("e.g. 12.5m, 1.2b, 250k — blank if you don't know yet")
        self.unit = QComboBox()
        self.unit.setToolTip("What a plain number like 12.5 means. Typing a suffix (12.5m) always wins.")
        for key, text in UNIT_LABELS:
            self.unit.addItem(text, key)
        self.unit.setCurrentIndex(max(0, self.unit.findData(ctx.store.settings.get("plain_unit", "coins"))))
        self.hint = label("", "small")
        self.fix = button("", kind="link", slot=self.apply_fix)
        self.fix.hide()
        self.mode.changed.connect(lambda *_: self.update_hint())
        self.edit.textChanged.connect(lambda *_: self.update_hint())
        self.unit.currentIndexChanged.connect(lambda *_: self.unit_changed())

    def row(self) -> QHBoxLayout:
        r = QHBoxLayout()
        r.setSpacing(8)
        r.addWidget(self.mode)
        r.addWidget(self.edit, 1)
        r.addWidget(self.unit)
        return r

    def hint_row(self) -> QHBoxLayout:
        r = QHBoxLayout()
        r.setSpacing(10)
        r.addWidget(self.hint, 1)
        r.addWidget(self.fix)
        return r

    def unit_changed(self):
        self.ctx.store.settings["plain_unit"] = self.unit.currentData()  # remembered for next time
        self.ctx.store.save()
        self.update_hint()

    def is_plain(self) -> bool:
        t = self.edit.text().strip().lower()
        return bool(t) and t[-1].isdigit()

    def per_unit(self) -> float | None:
        """None if blank. Raises ValueError if invalid."""
        if not self.edit.text().strip():
            return None
        v = parse_coins(self.edit.text(), self.unit.currentData())
        if self.mode.index() == 1:
            return v / max(self.qty_getter(), 1)
        return v

    def set_per_unit(self, v: float | None):
        self.mode.set_index(0)
        self.edit.setText(suffixed(v))

    def suspicious(self) -> bool:
        try:
            return looks_like_wrong_unit(self.per_unit(), self.reference())
        except ValueError:
            return False

    def apply_fix(self):
        if self.is_plain():
            self.unit.setCurrentIndex(self.unit.findData(self._suggest))
        else:  # had a suffix like '12.5' + 'coins'; rewrite with the suggested suffix
            num = "".join(ch for ch in self.edit.text() if ch.isdigit() or ch in ".,")
            self.edit.setText(num + self._suggest)

    def update_hint(self):
        self.fix.hide()
        try:
            per = self.per_unit()
        except ValueError:
            self.hint.setText("Not a valid amount — try 12.5m, 1.2b or 250k")
            self.hint.setStyleSheet(f"color: {theme.RED};")
            return
        self.hint.setStyleSheet("")
        q = self.qty_getter()
        if per is None:
            self.hint.setText("No amount yet — profit for this item stays blank until you add one.")
            return
        each = f"{exact_coins(per)} coins each ({fmt_coins(per)})"
        self.hint.setText(f"= {each} · total {fmt_coins(per * q)}" if q != 1 else f"= {each}")
        if self.suspicious():
            ref = self.reference()
            typed = "".join(ch for ch in self.edit.text() if ch.isdigit() or ch in ".,").replace(",", ".")
            try:
                typed_v = float(typed)
            except ValueError:
                typed_v = per
            self._suggest = best_unit(typed_v, ref)
            ref_txt = f" (market ≈ {fmt_coins(ref)})" if ref else ""
            self.hint.setText(f"Only {exact_coins(per)} coins each{ref_txt}. Meant {typed}{self._suggest.upper()}?")
            self.hint.setStyleSheet(f"color: {theme.AMBER};")
            self.fix.setText(f"Use {typed}{self._suggest.upper()}")
            self.fix.show()


class InvestmentDialog(QDialog):
    def __init__(self, parent, ctx, inv: Investment | None = None, template: Investment | None = None):
        """inv = edit that investment; template = new purchase of the same item (name/tag prefilled)."""
        super().__init__(parent)
        self.ctx, self.inv = ctx, inv
        self.template = template
        self.sales = [dict(s) for s in inv.sales] if inv else []
        self.data: dict | None = None
        self.seq = 0
        self.picked_rarity = (inv or template).rarity if (inv or template) else ""
        self.setWindowTitle("Edit investment" if inv else "Add investment")
        self.setMinimumWidth(600)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label("Edit investment" if inv else
                           f"Another purchase of {template.name}" if template else "Add an investment", "h2"))

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search any Skyblock item — Hyperion, Paladin Mineral Helmet Skin, Wither Catalyst…")
        self.search.addAction(theme.icon("search", theme.MUTED), QLineEdit.ActionPosition.LeadingPosition)
        self.results = QListWidget()
        self.results.setMaximumHeight(150)
        self.results.hide()
        self.search_status = label("", "small")
        lay.addWidget(self.search)
        lay.addWidget(self.results)
        lay.addWidget(self.search_status)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.name = QLineEdit()
        self.tag = QLineEdit()
        self.tag.setPlaceholderText("filled in when you pick an item, e.g. HYPERION")
        self.qty = QSpinBox()
        self.qty.setRange(1, 2_000_000_000)
        self.qty.setGroupSeparatorShown(True)
        self.cost = CostInput(ctx, self.qty.value, reference=lambda: (self.inv or self.template).price
                              if (self.inv or self.template) else None)
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("d MMM yyyy")
        self.date.setDate(QDate.currentDate())
        self.notes = QPlainTextEdit()
        self.notes.setFixedHeight(60)
        self.notes.setPlaceholderText("Optional")
        form.addRow("Item", self.name)
        form.addRow("Price tag", self.tag)
        form.addRow("Quantity", self.qty)
        form.addRow("Cost", self.cost.row())
        form.addRow("", self.cost.hint_row())
        form.addRow("Bought on", self.date)
        form.addRow("Notes", self.notes)
        lay.addLayout(form)

        if inv:
            self.name.setText(inv.name)
            self.tag.setText(inv.tag)
            self.qty.setValue(int(inv.qty))
            self.cost.set_per_unit(inv.cost_per)
            if inv.date:
                self.date.setDate(QDate.fromString(inv.date, "yyyy-MM-dd"))
            self.notes.setPlainText(inv.notes)
            if self.sales:
                lay.addWidget(label("Sales", "h3"))
                self.sales_tbl = QTableWidget(0, 3)
                self.sales_tbl.setHorizontalHeaderLabels(["Date", "Quantity", "Price each"])
                self.sales_tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
                self.sales_tbl.verticalHeader().setVisible(False)
                self.sales_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
                self.sales_tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
                self.sales_tbl.setFixedHeight(130)
                lay.addWidget(self.sales_tbl)
                lay.addWidget(button("Remove selected sale", "trash", "danger", icon_color=theme.RED,
                                     slot=self.remove_sale), alignment=Qt.AlignmentFlag.AlignLeft)
                self.fill_sales()
        elif template:
            self.name.setText(template.name)
            self.tag.setText(template.tag)
            self.search.hide()
            self.search_status.setText("Same item as the one you selected — enter this purchase's quantity "
                                       "and cost.")
        self.cost.update_hint()

        lay.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancel", kind="ghost", slot=self.reject))
        row.addWidget(button("Save changes" if inv else "Add investment", "check", "primary", slot=self.validate))
        lay.addLayout(row)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.run_search)
        self.search.textChanged.connect(lambda *_: self.timer.start())
        self.results.itemClicked.connect(self.pick)
        self.qty.valueChanged.connect(lambda *_: self.cost.update_hint())
        if not ctx.catalog.items:
            self.search_status.setText("Downloading the item list… search works online in the meantime.")
        (self.cost.edit if template else self.search).setFocus()

    # --- search -------------------------------------------------------------
    def run_search(self):
        term = self.search.text().strip()
        self.seq += 1
        if len(term) < 2:
            self.results.hide()
            self.search_status.setText("")
            return
        local = self.ctx.catalog.search(term)
        if local or self.ctx.catalog.items:
            self.show_results(local)
            return
        self.search_status.setText("Searching…")
        seq = self.seq
        run_task(coflnet.search_live, term,
                 on_ok=lambda items: self.seq == seq and self.show_results(items),
                 on_fail=lambda e: self.seq == seq and self.search_status.setText(
                     f"Search unavailable ({e}). Type the item and tag yourself."))

    def show_results(self, items):
        self.results.clear()
        for name, tag, tier in items[:40]:
            it = QListWidgetItem(f"{name}      {tag}")
            it.setData(Qt.ItemDataRole.UserRole, (name, tag, tier))
            it.setForeground(QBrush(QColor(theme.rarity_color(tier))))
            self.results.addItem(it)
        self.results.setVisible(bool(items))
        self.search_status.setText("Pick an item to fill in the name and price tag." if items
                                   else "No matches. You can type the item and its Coflnet tag yourself.")

    def pick(self, item):
        name, tag, tier = item.data(Qt.ItemDataRole.UserRole)
        self.name.setText(name)
        self.tag.setText(tag)
        self.picked_rarity = tier
        self.results.hide()
        self.search_status.setText(f"Selected {name}.")
        self.adjustSize()
        self.cost.edit.setFocus()

    # --- sales --------------------------------------------------------------
    def fill_sales(self):
        t = self.sales_tbl
        t.setRowCount(len(self.sales))
        for r, s in enumerate(self.sales):
            for c, txt in enumerate((s.get("date", ""), fmt_qty(s["qty"]), fmt_coins(s["price"]))):
                t.setItem(r, c, QTableWidgetItem(txt))

    def remove_sale(self):
        r = self.sales_tbl.currentRow()
        if r >= 0:
            del self.sales[r]
            self.fill_sales()

    def validate(self):
        name = self.name.text().strip()
        tag = self.tag.text().strip() or name.upper().replace(" ", "_")
        if not name:
            return QMessageBox.warning(self, APP, "Search for an item or type its name.")
        try:
            cost = self.cost.per_unit()
        except ValueError:
            return QMessageBox.warning(self, APP, "The cost isn't a valid amount. Try 12.5m, 1.2b or 250k.")
        if self.cost.suspicious() and QMessageBox.question(
                self, APP, f"The cost works out to only {exact_coins(cost)} coins each. Save it anyway?\n\n"
                           "Choose No to go back and pick millions (M) or add a suffix like 12.5m.") \
                != QMessageBox.StandardButton.Yes:
            return
        sold = sum(s["qty"] for s in self.sales)
        if self.qty.value() < sold:
            return QMessageBox.warning(self, APP, f"You've recorded {fmt_qty(sold)} sold, so the quantity "
                                                  "can't be lower than that.")
        self.data = dict(name=name, tag=tag, qty=self.qty.value(), cost_per=cost,
                         date=self.date.date().toString("yyyy-MM-dd"),
                         notes=self.notes.toPlainText().strip(), sales=self.sales, rarity=self.picked_rarity)
        self.accept()


class SaleDialog(QDialog):
    def __init__(self, parent, ctx, inv: Investment):
        super().__init__(parent)
        self.ctx, self.inv, self.tax, self.data = ctx, inv, ctx.store.tax, None
        held = int(inv.qty - sold_qty(inv))
        self.setWindowTitle("Record a sale")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(f"Sell {inv.name}", "h2"))
        bought = f", bought at {fmt_coins(inv.cost_per)} each" if inv.cost_per is not None else ""
        lay.addWidget(label(f"You hold {fmt_qty(held)}{bought}.", "muted"))
        form = QFormLayout()
        form.setSpacing(10)
        self.qty = QSpinBox()
        self.qty.setRange(1, max(held, 1))
        self.qty.setValue(max(held, 1))
        ref = lambda: inv.price or inv.cost_per  # noqa: E731
        self.price = CostInput(ctx, self.qty.value,
                               reference=ref, labels=("Price each", "Total received"))
        self.price.edit.setPlaceholderText("e.g. 60m")
        if inv.price:
            self.price.edit.setText(suffixed(round(inv.price)))
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("d MMM yyyy")
        self.date.setDate(QDate.currentDate())
        self.preview = label("")
        form.addRow("Quantity sold", self.qty)
        form.addRow("Sold for", self.price.row())
        form.addRow("", self.price.hint_row())
        form.addRow("Sold on", self.date)
        lay.addLayout(form)
        lay.addWidget(self.preview)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancel", kind="ghost", slot=self.reject))
        row.addWidget(button("Record sale", "check", "primary", slot=self.validate))
        lay.addLayout(row)
        self.qty.valueChanged.connect(lambda *_: self.update_preview())
        self.price.edit.textChanged.connect(lambda *_: self.update_preview())
        self.price.mode.changed.connect(lambda *_: self.update_preview())
        self.price.unit.currentIndexChanged.connect(lambda *_: self.update_preview())
        self.price.update_hint()
        self.update_preview()

    def update_preview(self):
        try:
            p = self.price.per_unit()
        except ValueError:
            p = None
        if p is None:
            self.preview.setText("")
            return
        q = self.qty.value()
        if self.inv.cost_per is None:
            self.preview.setText(f"You receive {fmt_coins(q * p)}. Add a cost to this item to see profit.")
            return
        pl = q * (p * (1 - self.tax) - self.inv.cost_per)
        pct = pl / (q * self.inv.cost_per) * 100 if self.inv.cost_per else None
        col = theme.tone_color(tone(pl))
        self.preview.setText(f"You receive {fmt_coins(q * p)} — profit "
                             f"<b style='color:{col}'>{fmt_coins(pl, True)}</b> ({fmt_pct(pct)})")

    def validate(self):
        try:
            p = self.price.per_unit()
            if p is None:
                raise ValueError
        except ValueError:
            return QMessageBox.warning(self, APP, "Enter what you sold it for, e.g. 60m or 1.5b.")
        self.data = {"qty": self.qty.value(), "price": p, "date": self.date.date().toString("yyyy-MM-dd")}
        self.accept()
