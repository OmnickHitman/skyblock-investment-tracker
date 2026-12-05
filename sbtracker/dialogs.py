"""Add/edit investment and record-sale dialogs."""
from __future__ import annotations

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QDateEdit, QDialog, QFormLayout, QHBoxLayout, QHeaderView,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from . import coflnet, theme
from .models import Investment, sold_qty
from .net import ApiError
from .util import fmt_coins, fmt_pct, fmt_qty, parse_coins, raw_coins, tone
from .widgets import Segmented, button, label, run_task

APP = "Skyblock Investment Tracker"


class CostInput:
    """A 'cost each / total cost' toggle with one amount box."""

    def __init__(self, qty_getter):
        self.qty_getter = qty_getter
        self.mode = Segmented([("Cost each", None), ("Total cost", None)])
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("e.g. 45m, 1.2b, 250k — leave blank if you don't know yet")
        self.hint = label("", "small")
        self.mode.changed.connect(lambda *_: self.update_hint())
        self.edit.textChanged.connect(lambda *_: self.update_hint())

    def per_unit(self) -> float | None:
        """None if blank. Raises ValueError if invalid."""
        if not self.edit.text().strip():
            return None
        v = parse_coins(self.edit.text())
        if self.mode.index() == 1:
            q = max(self.qty_getter(), 1)
            return v / q
        return v

    def set_per_unit(self, v: float | None):
        self.mode.set_index(0)
        self.edit.setText(raw_coins(v))

    def update_hint(self):
        try:
            per = self.per_unit()
        except ValueError:
            self.hint.setText("Not a valid amount — try 45m, 1.2b or 250k")
            self.hint.setStyleSheet(f"color: {theme.RED};")
            return
        self.hint.setStyleSheet("")
        q = self.qty_getter()
        if per is None:
            self.hint.setText("No cost yet — profit for this item stays blank until you add one.")
        elif self.mode.index() == 1:
            self.hint.setText(f"That's {fmt_coins(per)} each for {fmt_qty(q)} items.")
        else:
            self.hint.setText(f"Total cost: {fmt_coins(per * q)} coins.")


class InvestmentDialog(QDialog):
    def __init__(self, parent, ctx, inv: Investment | None = None):
        super().__init__(parent)
        self.ctx, self.inv = ctx, inv
        self.sales = [dict(s) for s in inv.sales] if inv else []
        self.data: dict | None = None
        self.seq = 0
        self.picked_rarity = inv.rarity if inv else ""
        self.setWindowTitle("Edit investment" if inv else "Add investment")
        self.setMinimumWidth(600)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label("Edit investment" if inv else "Add an investment", "h2"))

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
        self.cost = CostInput(self.qty.value)
        cost_row = QHBoxLayout()
        cost_row.addWidget(self.cost.mode)
        cost_row.addWidget(self.cost.edit, 1)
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
        form.addRow("Cost", cost_row)
        form.addRow("", self.cost.hint)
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
        self.search.setFocus()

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
            return QMessageBox.warning(self, APP, "The cost isn't a valid amount. Try 45m, 1.2b or 250k.")
        sold = sum(s["qty"] for s in self.sales)
        if self.qty.value() < sold:
            return QMessageBox.warning(self, APP, f"You've recorded {fmt_qty(sold)} sold, so the quantity "
                                                  "can't be lower than that.")
        self.data = dict(name=name, tag=tag, qty=self.qty.value(), cost_per=cost,
                         date=self.date.date().toString("yyyy-MM-dd"),
                         notes=self.notes.toPlainText().strip(), sales=self.sales, rarity=self.picked_rarity)
        self.accept()


class SaleDialog(QDialog):
    def __init__(self, parent, inv: Investment, tax: float):
        super().__init__(parent)
        self.inv, self.tax, self.data = inv, tax, None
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
        self.price = CostInput(self.qty.value)
        self.price.mode.buttons[0].setText("Price each")
        self.price.mode.buttons[1].setText("Total received")
        self.price.edit.setPlaceholderText("e.g. 60m")
        if inv.price:
            self.price.edit.setText(f"{inv.price:.0f}")
        prow = QHBoxLayout()
        prow.addWidget(self.price.mode)
        prow.addWidget(self.price.edit, 1)
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("d MMM yyyy")
        self.date.setDate(QDate.currentDate())
        self.preview = label("")
        form.addRow("Quantity sold", self.qty)
        form.addRow("Sold for", prow)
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
