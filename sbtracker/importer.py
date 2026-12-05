"""Import dialog (file or pasted text, with preview) and the bulk 'Fix cost units' dialog."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout,
                               QHeaderView, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import io_formats, theme
from .models import Board, new_id, now_iso
from .util import UNIT_LABELS, UNITS, exact_coins, fmt_coins, fmt_qty, looks_like_wrong_unit
from .widgets import Segmented, button, label

APP = "Skyblock Investment Tracker"


class ImportDialog(QDialog):
    """mode 'new' creates a board from the file; with a board, rows are added to it."""
    show_help = Signal()

    def __init__(self, parent, ctx, board: Board | None = None, path: str | None = None):
        super().__init__(parent)
        self.ctx, self.board = ctx, board
        self.rows: list[list[str]] | None = None
        self.result: io_formats.ImportResult | None = None
        self.result_board: Board | None = None
        self.added = []
        self.setWindowTitle("Import" if board is None else f"Import into {board.name}")
        self.setMinimumSize(900, 680)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 18)
        lay.setSpacing(12)
        lay.addWidget(label("Import a board" if board is None else f"Import into “{board.name}”", "h2"))
        lay.addWidget(label("Use a CSV, TXT or XLSX file in the import format, or paste the text an AI assistant "
                            "gave you.", "muted", wrap=True))

        src = QHBoxLayout()
        self.source = Segmented([("From a file", "file"), ("Paste text", "edit")])
        self.source.changed.connect(self.switch_source)
        src.addWidget(self.source)
        src.addStretch(1)
        src.addWidget(button("How the format works", "help", "ghost", slot=self.open_help))
        lay.addLayout(src)

        self.src_stack = QStackedWidget()
        fw = QWidget()
        fl = QHBoxLayout(fw)
        fl.setContentsMargins(0, 0, 0, 0)
        self.file_btn = button("Choose file…", "folder", slot=self.choose_file)
        self.file_lbl = label("No file chosen", "muted")
        fl.addWidget(self.file_btn)
        fl.addWidget(self.file_lbl, 1)
        self.src_stack.addWidget(fw)
        self.paste = QPlainTextEdit()
        self.paste.setPlaceholderText("Paste the CSV text here, starting with the # lines or the header row…")
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.paste.setFont(mono)
        self.paste.setFixedHeight(120)
        self.src_stack.addWidget(self.paste)
        self.src_stack.setFixedHeight(48)
        lay.addWidget(self.src_stack)

        opts = QHBoxLayout()
        opts.setSpacing(10)
        opts.addWidget(label("Plain numbers are in", "muted"))
        self.unit = QComboBox()
        self.unit.addItem("what the file says", None)
        for key, text in UNIT_LABELS:
            self.unit.addItem(text, key)
        self.unit.setToolTip("How to read a plain number like 12.5. Amounts with a suffix (12.5m) are always "
                             "read as written.")
        opts.addWidget(self.unit)
        self.combine = QCheckBox("Join split rows of one purchase")
        self.combine.setChecked(True)
        self.combine.setToolTip("Rows with the same item, tag, cost, date and notes become one investment "
                                "with several sales (that's how exported boards write split sales).")
        opts.addWidget(self.combine)
        opts.addStretch(1)
        if board is None:
            opts.addWidget(label("Board name", "muted"))
            self.name = QLineEdit()
            self.name.setMinimumWidth(200)
            self.name.setPlaceholderText("from the file, or type one")
            opts.addWidget(self.name)
        lay.addLayout(opts)

        self.unit_note = label("", "notice", wrap=True)
        self.unit_note.hide()
        lay.addWidget(self.unit_note)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["Line", "Item", "Tag", "Qty", "Cost each", "Bought", "Sale", "Notes"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.table, 1)

        self.problems = QListWidget()
        self.problems.setMaximumHeight(84)
        self.problems.hide()
        lay.addWidget(self.problems)

        foot = QHBoxLayout()
        self.summary = label("", "small", wrap=True)
        foot.addWidget(self.summary, 1)
        foot.addWidget(button("Cancel", kind="ghost", slot=self.reject))
        self.go = button("Import", "download", "primary", slot=self.do_import)
        self.go.setEnabled(False)
        foot.addWidget(self.go)
        lay.addLayout(foot)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self.load_paste)
        self.paste.textChanged.connect(lambda: self.timer.start())
        self.unit.currentIndexChanged.connect(lambda *_: self.reparse())
        self.combine.toggled.connect(lambda *_: self.update_summary())
        if path:
            self.load_file(path)

    # ---------------------------------------------------------------- sources
    def switch_source(self, i: int):
        self.src_stack.setCurrentIndex(i)
        self.src_stack.setFixedHeight(48 if i == 0 else 124)
        if i == 1:
            self.paste.setFocus()

    def open_help(self):
        self.show_help.emit()

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a file to import", str(Path.home()),
                                              "Import files (*.csv *.txt *.xlsx);;All files (*)")
        if path:
            self.load_file(path)

    def load_file(self, path: str):
        p = Path(path)
        try:
            self.rows = io_formats.read_rows(p)
        except Exception as e:  # unreadable file
            self.rows = None
            self.file_lbl.setText(f"{p.name} — {e}")
            self.file_lbl.setStyleSheet(f"color: {theme.RED};")
            self.reparse()
            return
        self.file_lbl.setText(p.name)
        self.file_lbl.setStyleSheet("")
        if self.board is None and not self.name.text().strip():
            self.default_name = p.stem
        self.reparse()

    def load_paste(self):
        text = self.paste.toPlainText()
        self.rows = io_formats.rows_from_text(text) if text.strip() else None
        self.reparse()

    # ---------------------------------------------------------------- preview
    def reparse(self):
        if not self.rows:
            self.result = None
            self.table.setRowCount(0)
            self.problems.hide()
            self.unit_note.hide()
            self.summary.setText("")
            self.go.setEnabled(False)
            return
        r = io_formats.parse_rows(self.rows, self.unit.currentData(), self.ctx.catalog)
        self.result = r
        if self.board is None and r.board_name and not self.name.text().strip():
            self.name.setPlaceholderText(r.board_name)
        if self.unit.currentData() is None:
            self.unit.setItemText(0, f"what the file says ({dict(UNIT_LABELS)[r.unit or 'coins']})")

        t = self.table
        t.setUpdatesEnabled(False)
        t.setRowCount(len(r.lots))
        amber = QBrush(QColor(theme.AMBER))
        for row, lot in enumerate(r.lots):
            sale = ""
            if lot.sale:
                sale = f"{fmt_qty(lot.sale['qty'])} × {fmt_coins(lot.sale['price'])}"
                if lot.sale.get("date"):
                    sale += f" on {lot.sale['date']}"
            vals = [str(lot.line), lot.name, lot.tag, fmt_qty(lot.qty),
                    fmt_coins(lot.cost_each) if lot.cost_each is not None else "—", lot.bought_on or "—", sale,
                    lot.notes]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 2 and not lot.tag_found:
                    it.setForeground(amber)
                    it.setToolTip("Not found in the item list — this is a guess.")
                if c == 4 and looks_like_wrong_unit(lot.cost_each, None):
                    it.setForeground(amber)
                    it.setToolTip(f"{exact_coins(lot.cost_each)} coins — is this meant to be in millions?")
                if c in (0, 3, 4):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                t.setItem(row, c, it)
        t.resizeColumnsToContents()
        t.setColumnWidth(1, min(max(t.columnWidth(1), 160), 300))
        t.setUpdatesEnabled(True)

        self.problems.clear()
        for e in r.errors:
            it = QListWidgetItem(f"Skipped — {e}")
            it.setForeground(QBrush(QColor(theme.RED)))
            self.problems.addItem(it)
        for w in r.warnings:
            it = QListWidgetItem(w)
            it.setForeground(amber)
            self.problems.addItem(it)
        self.problems.setVisible(bool(r.errors or r.warnings))

        costs = [lot.cost_each for lot in r.lots if lot.cost_each is not None]
        low = sum(1 for c in costs if looks_like_wrong_unit(c, None))
        if costs and low >= max(1, len(costs) // 2) and (self.unit.currentData() or r.unit or "coins") == "coins":
            self.unit_note.setText(f"{low} of {len(costs)} costs are under 1,000 coins. If your sheet writes 12.5 "
                                   "for 12.5M, set “Plain numbers are in” to millions.")
            self.unit_note.show()
        else:
            self.unit_note.hide()
        self.update_summary()

    def update_summary(self):
        r = self.result
        if not r:
            return
        invs = io_formats.group_lots(r.lots, self.combine.isChecked())
        n = len(invs)
        parts = [f"{n} investment{'s' if n != 1 else ''} ready"]
        if len(r.lots) != n:
            parts.append(f"from {len(r.lots)} rows")
        if r.errors:
            parts.append(f"{len(r.errors)} row{'s' if len(r.errors) != 1 else ''} skipped")
        missing = sum(1 for i in invs if i.cost_per is None)
        if missing:
            parts.append(f"{missing} without a cost")
        self.summary.setText(", ".join(parts) + ".")
        self.go.setEnabled(n > 0)
        self.go.setText(f"Import {n}" if n else "Import")

    # ---------------------------------------------------------------- import
    def do_import(self):
        r = self.result
        if not r or not r.lots:
            return
        invs = io_formats.group_lots(r.lots, self.combine.isChecked())
        tiers = {tag: tier for _, tag, tier in self.ctx.catalog.items}
        for i in invs:  # rarity colors for known items
            i.rarity = tiers.get(i.tag, "")
        if self.board is None:
            name = self.name.text().strip() or r.board_name or getattr(self, "default_name", "") or "Imported board"
            b = Board(id=new_id(), name=name, color=self.ctx.store.next_color(), created=now_iso())
            if r.player:
                b.player_name, b.profile_name = r.player, r.profile
            b.investments = invs
            self.ctx.store.add_board(b)
            self.result_board = b
        else:
            self.board.investments.extend(invs)
            self.ctx.store.save()
            self.result_board = self.board
        self.added = invs
        self.accept()


class FixUnitsDialog(QDialog):
    """Multiply the costs of chosen investments, e.g. 12.5 -> 12.5M."""

    def __init__(self, parent, ctx, board: Board):
        super().__init__(parent)
        self.ctx, self.board = ctx, board
        self.changed = 0
        self.setWindowTitle("Fix cost units")
        self.setMinimumSize(720, 560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.setSpacing(12)
        lay.addWidget(label("Fix cost units", "h2"))
        lay.addWidget(label("Typed 12.5 when you meant 12.5M? Tick the investments to fix and choose what the "
                            "numbers should have been. Costs that look too small are ticked for you.", "muted",
                            wrap=True))
        row = QHBoxLayout()
        row.addWidget(label("The ticked amounts are in", "muted"))
        self.unit = QComboBox()
        for key, text in UNIT_LABELS[1:]:
            self.unit.addItem(text, key)
        self.unit.setCurrentIndex(1)
        row.addWidget(self.unit)
        self.sales = QCheckBox("Also fix tiny sale prices")
        self.sales.setChecked(True)
        self.sales.setToolTip("Sale prices under 10,000 coins are multiplied too; normal ones are left alone.")
        row.addWidget(self.sales)
        row.addStretch(1)
        row.addWidget(button("Tick all", kind="ghost", slot=lambda: self.tick(True)))
        row.addWidget(button("Untick all", kind="ghost", slot=lambda: self.tick(False)))
        lay.addLayout(row)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Item", "Cost now", "Becomes", "Market price"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2, 3):
            self.table.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(c, 130)
        lay.addWidget(self.table, 1)
        foot = QHBoxLayout()
        self.summary = label("", "small")
        foot.addWidget(self.summary, 1)
        foot.addWidget(button("Cancel", kind="ghost", slot=self.reject))
        foot.addWidget(button("Fix ticked costs", "check", "primary", slot=self.apply))
        lay.addLayout(foot)
        self.invs = [i for i in board.investments if i.cost_per is not None]
        self.table.setRowCount(len(self.invs))
        for r, i in enumerate(self.invs):
            it = QTableWidgetItem(i.name)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if looks_like_wrong_unit(i.cost_per, i.price)
                             else Qt.CheckState.Unchecked)
            self.table.setItem(r, 0, it)
            self.table.setItem(r, 1, QTableWidgetItem(exact_coins(i.cost_per)))
            self.table.setItem(r, 3, QTableWidgetItem(fmt_coins(i.price)))
        self.unit.currentIndexChanged.connect(lambda *_: self.preview())
        self.table.itemChanged.connect(lambda *_: self.preview())
        self.preview()

    def tick(self, on: bool):
        for r in range(self.table.rowCount()):
            self.table.item(r, 0).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def preview(self):
        mult = UNITS[self.unit.currentData()]
        self.table.blockSignals(True)
        n = 0
        for r, i in enumerate(self.invs):
            on = self.table.item(r, 0).checkState() == Qt.CheckState.Checked
            n += on
            it = QTableWidgetItem(fmt_coins(i.cost_per * mult) if on else "")
            it.setForeground(QBrush(QColor(theme.GREEN)))
            self.table.setItem(r, 2, it)
        self.table.blockSignals(False)
        self.summary.setText(f"{n} investment{'s' if n != 1 else ''} ticked.")

    def apply(self):
        mult = UNITS[self.unit.currentData()]
        for r, i in enumerate(self.invs):
            if self.table.item(r, 0).checkState() == Qt.CheckState.Checked:
                i.cost_per *= mult
                if self.sales.isChecked():
                    for s in i.sales:
                        if s["price"] < 10_000:
                            s["price"] *= mult
                self.changed += 1
        self.ctx.store.save()
        self.accept()
