"""A single board: overview dashboard and investments table."""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
                               QLineEdit, QMenu, QMessageBox, QScrollArea, QStackedWidget, QTableView,
                               QVBoxLayout, QWidget)

from .. import charts, coflnet, io_formats, theme
from ..dialogs import InvestmentDialog, SaleDialog
from ..importer import FixUnitsDialog, ImportDialog
from ..models import Board, Investment, held_qty, market_value, new_id, summarize_board
from ..net import ApiError
from ..table import C_COST, C_DATE, C_ITEM, ID_ROLE, InvestmentFilter, InvestmentModel
from ..util import fmt_coins, fmt_pct, looks_like_wrong_unit, tone
from ..widgets import Segmented, StatCard, button, color_dot, label
from .common import board_actions_menu

APP = "Skyblock Investment Tracker"
STALE_SECONDS = 15 * 60
FILTERS = ["All", "Holding", "Partial", "Sold", "Missing cost", "Check units"]


class RefreshWorker(QThread):
    progress = Signal(int, int, str)
    result = Signal(str, object, object)
    error = Signal(str, str)
    done = Signal()

    def __init__(self, jobs, duration, mode):
        super().__init__()
        self.jobs, self.duration, self.mode = jobs, duration, mode
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        cache = {}
        n = len(self.jobs)
        for i, (iid, tag) in enumerate(self.jobs):
            if self._stop:
                break
            self.progress.emit(i, n, tag)
            if tag not in cache:
                try:
                    cache[tag] = coflnet.summarize(coflnet.fetch_history(tag, self.duration), self.mode)
                except ApiError as e:
                    cache[tag] = e
            r = cache[tag]
            if isinstance(r, Exception):
                self.error.emit(iid, str(r))
            elif r[0] is None:
                self.error.emit(iid, "No recent sales on SkyCofl for this tag")
            else:
                self.result.emit(iid, r[0], r[1])
        self.done.emit()


class NoticeBar(QFrame):
    """Amber bar with a message and up to two action buttons."""

    def __init__(self):
        super().__init__()
        self.setStyleSheet("QFrame#noticeBar { background: #2e2414; border: 1px solid #4a3a1c; border-radius: 10px; }")
        self.setObjectName("noticeBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 10, 8)
        lay.setSpacing(10)
        self.text = label("", wrap=True)
        self.text.setStyleSheet(f"color: {theme.AMBER};")
        lay.addWidget(self.text, 1)
        self.btns = []
        self.actions = [None, None]
        for k in range(2):
            b = button("", kind="ghost", slot=lambda _=False, k=k: self.actions[k] and self.actions[k]())
            b.setStyleSheet(f"QPushButton {{ color: {theme.AMBER}; border: 1px solid #5a4620; }}"
                            f" QPushButton:hover {{ background: #3a2e18; }}")
            lay.addWidget(b)
            self.btns.append(b)
        self.hide()

    def set(self, text: str, actions: list[tuple[str, object]]):
        self.text.setText(text)
        for k, (b, a) in enumerate(zip(self.btns, actions + [None] * (2 - len(actions)))):
            b.setVisible(a is not None)
            self.actions[k] = a[1] if a else None
            if a:
                b.setText(a[0])
        self.show()


class BoardPage(QWidget):
    home = Signal()
    changed = Signal()
    add_from_player = Signal(object)
    show_howto = Signal()

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.board: Board | None = None
        self.demo = False
        self.worker: RefreshWorker | None = None
        self.errors: list[tuple[str, str]] = []
        self.overview_dirty = True
        self.setObjectName("page")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- top bar ---------------------------------------------------------
        bar = QFrame()
        bar.setObjectName("topbar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(20, 14, 24, 14)
        bl.setSpacing(10)
        self.home_btn = button("Home", "back", "ghost", slot=self.go_home)
        bl.addWidget(self.home_btn)
        self.dot = color_dot(theme.GOLD, 12)
        bl.addSpacing(6)
        bl.addWidget(self.dot)
        tcol = QVBoxLayout()
        tcol.setSpacing(0)
        self.title = label("", "h2")
        self.subtitle = label("", "small")
        tcol.addWidget(self.title)
        tcol.addWidget(self.subtitle)
        bl.addLayout(tcol)
        self.star_btn = button("", None, "star", tip="Favorite", slot=self.toggle_star)
        bl.addWidget(self.star_btn)
        bl.addStretch(1)
        self.progress = label("", "small")
        bl.addWidget(self.progress)
        self.refresh_btn = button("Refresh prices", "refresh", tip="F5", slot=lambda: self.refresh_prices())
        bl.addWidget(self.refresh_btn)
        self.add_btn = button("Add", "plus", "primary", tip="Ctrl+N adds an item manually")
        self.add_menu = QMenu(self)
        self.add_menu.addAction(theme.icon("edit", theme.MUTED), "Add an item manually", self.add_investment)
        self.add_menu.addAction(theme.icon("box", theme.MUTED), "Add from player storage…",
                                lambda: self.add_from_player.emit(self.board))
        self.add_menu.addAction(theme.icon("file", theme.MUTED), "Import from a file or pasted text…",
                                self.import_into)
        self.add_btn.clicked.connect(lambda: self.add_menu.exec(self.add_btn.mapToGlobal(
            self.add_btn.rect().bottomLeft())))
        bl.addWidget(self.add_btn)
        self.more_btn = button("", "more", "ghost", tip="Board options")
        self.more_btn.clicked.connect(self.show_board_menu)
        bl.addWidget(self.more_btn)
        root.addWidget(bar)

        # ---- tabs ------------------------------------------------------------
        body = QWidget()
        body.setObjectName("page")
        b = QVBoxLayout(body)
        b.setContentsMargins(28, 18, 28, 20)
        b.setSpacing(12)
        tabs_row = QHBoxLayout()
        self.tabs = Segmented([("Overview", "chart"), ("Investments", "list")])
        self.tabs.changed.connect(self.switch_tab)
        tabs_row.addWidget(self.tabs)
        tabs_row.addStretch(1)
        self.refreshed_lbl = label("", "small")
        tabs_row.addWidget(self.refreshed_lbl)
        b.addLayout(tabs_row)
        self.notice = NoticeBar()
        b.addWidget(self.notice)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.build_overview())
        self.stack.addWidget(self.build_investments())
        b.addWidget(self.stack, 1)
        root.addWidget(body, 1)

        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(lambda: self.refresh_prices(quiet=True))
        for keys, fn in (("F5", lambda: self.refresh_prices()), ("Ctrl+N", self.add_investment),
                         ("Ctrl+F", self.focus_filter)):
            sc = QShortcut(QKeySequence(keys), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)

    # ------------------------------------------------------------------ build
    def build_overview(self):
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        inner.setObjectName("pageInner")
        sc.setWidget(inner)
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 4, 0)
        v.setSpacing(14)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.cards = {}
        for key, title in (("value", "Board value"), ("invested", "Total invested"), ("unreal", "Unrealized"),
                           ("real", "Realized"), ("total", "Total profit"), ("roi", "Return")):
            c = StatCard(title)
            self.cards[key] = c
            row.addWidget(c, 1)
        v.addLayout(row)
        mid = QHBoxLayout()
        mid.setSpacing(12)
        self.pl_view = charts.chart_view(330)
        self.alloc_view = charts.chart_view(330)
        mid.addWidget(self.pl_view, 3)
        mid.addWidget(self.alloc_view, 2)
        v.addLayout(mid)
        self.hist_view = charts.chart_view(290)
        v.addWidget(self.hist_view)
        v.addStretch(1)
        return sc

    def build_investments(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.filter_text = QLineEdit()
        self.filter_text.setPlaceholderText("Filter… (Ctrl+F)")
        self.filter_text.addAction(theme.icon("search", theme.MUTED), QLineEdit.ActionPosition.LeadingPosition)
        self.filter_text.setMinimumWidth(220)
        self.filter_status = QComboBox()
        self.filter_status.addItems(FILTERS)
        self.filter_text.textChanged.connect(lambda *_: self.apply_filter())
        self.filter_status.currentIndexChanged.connect(lambda *_: self.apply_filter())
        bar.addWidget(self.filter_text)
        bar.addWidget(self.filter_status)
        bar.addStretch(1)
        self.sale_btn = button("Record sale", "dollar", slot=self.record_sale)
        self.edit_btn = button("Edit", "edit", slot=self.edit_investment)
        self.del_btn = button("Delete", "trash", "danger", icon_color=theme.RED, slot=self.delete_selected)
        self.export_btn = button("Export", "download", "ghost")
        self.export_btn.clicked.connect(lambda: self.export_menu().exec(
            self.export_btn.mapToGlobal(self.export_btn.rect().bottomLeft())))
        for x in (self.sale_btn, self.edit_btn, self.del_btn, self.export_btn):
            bar.addWidget(x)
        v.addLayout(bar)

        self.model = InvestmentModel(self.ctx)
        self.proxy = InvestmentFilter()
        self.proxy.setSourceModel(self.model)
        self.model.edited.connect(self.on_inline_edit)
        self.model.edit_failed.connect(lambda msg: self.ctx.toast(msg, "warn"))
        t = QTableView()
        t.setModel(self.proxy)
        t.setAlternatingRowColors(True)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        t.setEditTriggers(QAbstractItemView.EditTrigger.EditKeyPressed)
        t.verticalHeader().setVisible(False)
        t.verticalHeader().setDefaultSectionSize(38)
        t.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        t.setShowGrid(False)
        t.setWordWrap(False)
        t.setSortingEnabled(True)
        hh = t.horizontalHeader()
        hh.setMinimumSectionSize(56)
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hh.setSectionResizeMode(C_ITEM, QHeaderView.ResizeMode.Stretch)
        hh.setSortIndicator(C_ITEM, Qt.SortOrder.AscendingOrder)
        hh.setHighlightSections(False)
        t.doubleClicked.connect(self.on_double_click)
        t.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        t.customContextMenuRequested.connect(self.context_menu)
        t.selectionModel().selectionChanged.connect(lambda *_: self.update_buttons())
        for keys, fn in ((QKeySequence.StandardKey.Delete, self.delete_selected),
                         (QKeySequence("Return"), self.edit_investment), (QKeySequence("Ctrl+D"), self.buy_more)):
            sc = QShortcut(keys, t)
            sc.setContext(Qt.ShortcutContext.WidgetShortcut)
            sc.activated.connect(fn)
        self.table = t
        v.addWidget(t, 1)

        self.empty = QWidget()
        el = QVBoxLayout(self.empty)
        el.addStretch(1)
        el.addWidget(label("Nothing on this board yet", "h3"), 0, Qt.AlignmentFlag.AlignHCenter)
        el.addWidget(label("Add items manually, pull them from a player's storage, or import your old sheet.",
                           "muted"), 0, Qt.AlignmentFlag.AlignHCenter)
        er = QHBoxLayout()
        er.addStretch(1)
        er.addWidget(button("Add manually", "edit", slot=self.add_investment))
        er.addWidget(button("Import a sheet", "file", slot=self.import_into))
        er.addWidget(button("Add from player storage", "box", "primary",
                            slot=lambda: self.add_from_player.emit(self.board)))
        er.addStretch(1)
        el.addLayout(er)
        el.addStretch(2)
        v.addWidget(self.empty, 1)
        return w

    # ---------------------------------------------------------------- loading
    def load(self, board: Board, demo: bool = False):
        self.stop_worker()
        self.board = board
        self.demo = demo
        if not demo:
            board.opened = datetime.now().isoformat(timespec="seconds")
            self.ctx.store.save()
        self.tabs.set_index(0)
        self.stack.setCurrentIndex(0)
        self.filter_text.blockSignals(True)
        self.filter_text.clear()
        self.filter_text.blockSignals(False)
        self.filter_status.blockSignals(True)
        self.filter_status.setCurrentIndex(0)
        self.filter_status.blockSignals(False)
        self.proxy.set_filter("", "All")
        self.render_all()
        self.setup_timer()
        s = self.ctx.store.settings
        if not demo and s.get("refresh_on_open") and board.investments and self.is_stale():
            QTimer.singleShot(300, lambda: self.board is board and self.is_stale()
                              and self.refresh_prices(quiet=True))

    def is_stale(self) -> bool:
        if not self.board.last_refresh:
            return True
        try:
            age = time.time() - datetime.fromisoformat(self.board.last_refresh).timestamp()
        except ValueError:
            return True
        return age > STALE_SECONDS

    def setup_timer(self):
        m = int(self.ctx.store.settings.get("auto_minutes", 0) or 0)
        self.auto_timer.stop()
        if m > 0 and self.board and not self.demo:
            self.auto_timer.start(m * 60_000)

    def go_home(self):
        self.stop_worker()
        self.auto_timer.stop()
        self.home.emit()

    def save(self):
        if not self.demo:
            self.ctx.store.save()
        self.changed.emit()

    def switch_tab(self, i: int):
        self.stack.setCurrentIndex(i)
        if i == 0 and self.overview_dirty:
            self.render_overview()

    def focus_filter(self):
        self.tabs.set_index(1)
        self.switch_tab(1)
        self.filter_text.setFocus()
        self.filter_text.selectAll()

    # ---------------------------------------------------------------- render
    def render_all(self):
        """Full refresh: header, overview, and the table's rows (use after adding/removing items)."""
        if not self.board:
            return
        self.render_header()
        self.model.set_rows(self.board.investments)
        self.size_columns()
        self.after_change()

    def after_change(self):
        """Cheap refresh after values changed: header notice, empty state, overview (lazily)."""
        self.update_notice()
        has = bool(self.board.investments)
        self.table.setVisible(has)
        self.empty.setVisible(not has)
        self.update_buttons()
        if self.stack.currentIndex() == 0:
            self.render_overview()
        else:
            self.overview_dirty = True

    def size_columns(self):
        t = self.table
        t.setUpdatesEnabled(False)
        for c in range(1, self.model.columnCount()):
            t.resizeColumnToContents(c)
            t.setColumnWidth(c, t.columnWidth(c) + 10)
        t.setUpdatesEnabled(True)

    def render_header(self):
        b = self.board
        self.title.setText(b.name)
        self.subtitle.setText(b.subtitle)
        self.dot.setStyleSheet(f"background: {b.color}; border-radius: 6px;")
        self.star_btn.setIcon(theme.icon("star", theme.GOLD if b.favorite else theme.FAINT, 18, filled=b.favorite))
        self.star_btn.setToolTip("Remove from favorites" if b.favorite else "Add to favorites")
        if b.last_refresh:
            try:
                when = datetime.fromisoformat(b.last_refresh).strftime("%d %b, %H:%M")
            except ValueError:
                when = b.last_refresh
        else:
            when = "never"
        dur = {"day": "1 day", "week": "1 week", "month": "1 month", "full": "all time"}.get(
            self.ctx.store.settings["duration"], "")
        self.refreshed_lbl.setText(f"Prices refreshed {when} · {dur} window · data from SkyCofl")

    def update_notice(self):
        invs = self.board.investments
        wrong = sum(1 for i in invs if looks_like_wrong_unit(i.cost_per, i.price))
        missing = sum(1 for i in invs if i.cost_per is None)
        if wrong:
            self.notice.set(f"{wrong} cost{'s look' if wrong != 1 else ' looks'} far too small — e.g. 12.5 typed "
                            "for 12.5M. Profit for those items is wrong until fixed.",
                            [("Fix cost units…", self.fix_units), ("Show them", lambda: self.show_filter(5))])
        elif missing:
            self.notice.set(f"{missing} item{'s have' if missing != 1 else ' has'} no cost yet, so profit leaves "
                            f"{'them' if missing != 1 else 'it'} out.", [("Show them", lambda: self.show_filter(4))])
        else:
            self.notice.hide()

    def show_filter(self, idx: int):
        self.tabs.set_index(1)
        self.switch_tab(1)
        self.filter_status.setCurrentIndex(idx)

    def render_overview(self):
        self.overview_dirty = False
        s = summarize_board(self.board, self.ctx.store.tax)
        c = self.cards
        c["value"].set(fmt_coins(s["value"]), f"{s['missing_price']} without a price" if s["missing_price"]
                       else "at current prices")
        c["invested"].set(fmt_coins(s["invested"]), f"{s['n']} investment{'s' if s['n'] != 1 else ''}")
        c["unreal"].set(fmt_coins(s["unreal"], True), f"{fmt_pct(s['unreal_pct'])} on items held"
                        if s["unreal_pct"] is not None else "on items you still hold", tone(s["unreal"]))
        c["real"].set(fmt_coins(s["real"], True), f"from {s['n_sales']} sale{'s' if s['n_sales'] != 1 else ''}",
                      tone(s["real"]))
        c["total"].set(fmt_coins(s["total"], True), "realized + unrealized", tone(s["total"]))
        c["roi"].set(fmt_pct(s["roi"]) if s["roi"] is not None else "—", "on total invested", tone(s["roi"]))
        self.pl_view.setChart(charts.pl_chart(s["pl_items"]))
        self.alloc_view.setChart(charts.alloc_chart(s["val_items"]))
        self.hist_view.setChart(charts.history_chart(self.board.history))

    def apply_filter(self):
        self.proxy.set_filter(self.filter_text.text(), self.filter_status.currentText())
        self.update_buttons()

    def update_buttons(self):
        n = len(self.selected_invs())
        self.sale_btn.setEnabled(n == 1)
        self.edit_btn.setEnabled(n == 1)
        self.del_btn.setEnabled(n >= 1)
        self.del_btn.setText(f"Delete {n}" if n > 1 else "Delete")

    # ---------------------------------------------------------------- selection
    def selected_invs(self) -> list[Investment]:
        if not self.board:
            return []
        rows = self.table.selectionModel().selectedRows()
        ids = [self.proxy.index(r.row(), 0).data(ID_ROLE) for r in rows]
        return [i for i in (self.board.find(x) for x in ids) if i]

    def current_inv(self) -> Investment | None:
        sel = self.selected_invs()
        if len(sel) == 1:
            return sel[0]
        idx = self.table.currentIndex()
        if idx.isValid() and not sel:
            return self.board.find(self.proxy.index(idx.row(), 0).data(ID_ROLE))
        return None

    def select_inv(self, inv: Investment):
        try:
            r = self.model.rows.index(inv)
        except ValueError:
            return
        idx = self.proxy.mapFromSource(self.model.index(r, 0))
        if idx.isValid():
            self.table.selectionModel().select(idx, QItemSelectionModel.SelectionFlag.ClearAndSelect |
                                               QItemSelectionModel.SelectionFlag.Rows)
            self.table.scrollTo(idx)

    # ---------------------------------------------------------------- actions
    def toggle_star(self):
        self.board.favorite = not self.board.favorite
        self.save()
        self.render_header()

    def show_board_menu(self):
        m = board_actions_menu(self, self.ctx, self.board, lambda: (self.render_header(), self.changed.emit()),
                               self.go_home)
        first = m.actions()[0]
        fix = m.addAction(theme.icon("coins", theme.MUTED), "Fix cost units…", self.fix_units)
        m.insertAction(first, fix)
        imp = m.addAction(theme.icon("file", theme.MUTED), "Import into this board…", self.import_into)
        m.insertAction(first, imp)
        m.insertSeparator(first)
        m.exec(self.more_btn.mapToGlobal(self.more_btn.rect().bottomLeft()))

    def on_double_click(self, idx):
        if idx.column() in (C_COST, C_DATE):
            self.table.edit(idx)  # quick inline edit
        else:
            self.edit_investment()

    def on_inline_edit(self, inv: Investment):
        self.save()
        self.after_change()

    def context_menu(self, pos):
        idx = self.table.indexAt(pos)
        if idx.isValid() and not self.table.selectionModel().isRowSelected(idx.row()):
            self.table.selectRow(idx.row())
        sel = self.selected_invs()
        if not sel:
            return
        m = QMenu(self)
        if len(sel) == 1:
            inv = sel[0]
            m.addAction(theme.icon("edit", theme.MUTED), "Edit…\tEnter", self.edit_investment)
            m.addAction(theme.icon("coins", theme.MUTED), "Edit cost here\tF2",
                        lambda: self.table.edit(self.proxy.index(self.table.currentIndex().row(), C_COST)))
            m.addAction(theme.icon("dollar", theme.MUTED), "Record sale…", self.record_sale)
            m.addAction(theme.icon("plus", theme.MUTED), "Bought more of this…\tCtrl+D", self.buy_more)
            m.addSeparator()
            m.addAction("Copy price tag", lambda: QGuiApplication.clipboard().setText(inv.tag))
        m.addAction(theme.icon("trash", theme.RED),
                    f"Delete {len(sel)} investments\tDel" if len(sel) > 1 else "Delete\tDel", self.delete_selected)
        m.exec(self.table.viewport().mapToGlobal(pos))

    def add_investment(self, template: Investment | None = None):
        if self.demo or not self.board:
            return
        dlg = InvestmentDialog(self, self.ctx, template=template)
        if dlg.exec() and dlg.data:
            inv = Investment(id=new_id(), **dlg.data)
            if template and inv.tag == template.tag and inv.price is None:
                inv.price, inv.volume, inv.updated = template.price, template.volume, template.updated
            self.board.investments.append(inv)
            self.save()
            self.model.add_rows([inv])
            self.after_change()
            self.tabs.set_index(1)
            self.switch_tab(1)
            self.select_inv(inv)
            if inv.price is None:
                self.refresh_prices(only={inv.id}, quiet=True)

    def buy_more(self):
        inv = self.current_inv()
        if inv:
            self.add_investment(template=inv)

    def edit_investment(self):
        inv = self.current_inv()
        if not inv:
            return
        dlg = InvestmentDialog(self, self.ctx, inv)
        if dlg.exec() and dlg.data:
            tag_changed = dlg.data["tag"] != inv.tag
            for k, v in dlg.data.items():
                if k == "rarity" and not v:
                    continue
                setattr(inv, k, v)
            if tag_changed:
                inv.price = inv.volume = None
            self.save()
            self.model.refresh_inv(inv)  # only this row repaints
            self.after_change()
            if tag_changed:
                self.refresh_prices(only={inv.id}, quiet=True)

    def record_sale(self):
        inv = self.current_inv()
        if not inv:
            return
        if held_qty(inv) <= 0:
            self.ctx.toast("Everything from this investment is already sold.", "info")
            return
        dlg = SaleDialog(self, self.ctx, inv)
        if dlg.exec() and dlg.data:
            inv.sales.append(dlg.data)
            self.save()
            self.model.refresh_inv(inv)
            self.after_change()
            self.ctx.toast(f"Sale recorded for {inv.name}.", "success")

    def delete_selected(self):
        sel = self.selected_invs()
        if not sel or self.demo:
            return
        b = self.board
        removed = [(b.investments.index(i), i) for i in sel]
        for _, i in removed:
            b.investments.remove(i)
        self.save()
        self.model.remove_rows(sel)
        self.after_change()

        def undo():
            if self.ctx.store.board(b.id) is None:
                return
            for pos, i in sorted(removed, key=lambda x: x[0]):
                b.investments.insert(min(pos, len(b.investments)), i)
            self.ctx.store.save()
            if self.board is b:
                self.model.add_rows([i for _, i in removed])
                self.after_change()
            self.ctx.toast("Restored.", "success")

        what = f"“{sel[0].name}”" if len(sel) == 1 else f"{len(sel)} investments"
        self.ctx.toast(f"Deleted {what}.", "info", action=("Undo", undo), ms=8000)

    def fix_units(self):
        if self.demo:
            return
        dlg = FixUnitsDialog(self, self.ctx, self.board)
        if dlg.exec() and dlg.changed:
            self.model.refresh_all()
            self.after_change()
            self.ctx.toast(f"Fixed the cost of {dlg.changed} investment{'s' if dlg.changed != 1 else ''}.",
                           "success")

    def import_into(self):
        if self.demo or not self.board:
            return
        dlg = ImportDialog(self, self.ctx, self.board)
        dlg.show_help.connect(lambda: (dlg.reject(), self.show_howto.emit()))
        if dlg.exec() and dlg.added:
            self.render_all()
            self.ctx.toast(f"Imported {len(dlg.added)} investment(s).", "success")
            self.refresh_prices(only={i.id for i in dlg.added}, quiet=True)

    # ---------------------------------------------------------------- export
    def export_menu(self) -> QMenu:
        m = QMenu(self)
        m.addAction(theme.icon("file", theme.MUTED), "Import-ready CSV (backup / move to another PC)…",
                    lambda: self.export("csv"))
        m.addAction(theme.icon("grid", theme.MUTED), "Excel workbook (.xlsx)…", lambda: self.export("xlsx"))
        m.addAction(theme.icon("list", theme.MUTED), "Text summary (.txt)…", lambda: self.export("txt"))
        m.addSeparator()
        m.addAction("Copy summary to clipboard", self.copy_summary)
        return m

    def export(self, kind: str):
        name = io_formats.safe_filename(self.board.name)
        filters = {"csv": "CSV (*.csv)", "xlsx": "Excel workbook (*.xlsx)", "txt": "Text (*.txt)"}
        path, _ = QFileDialog.getSaveFileName(self, "Export board", str(Path.home() / f"{name}.{kind}"),
                                              filters[kind])
        if not path:
            return
        p = Path(path)
        try:
            if kind == "csv":
                io_formats.write_import_csv(self.board, p)
            elif kind == "xlsx":
                io_formats.write_xlsx(self.board, p, self.ctx.store.tax)
            else:
                p.write_text(io_formats.summary_text(self.board, self.ctx.store.tax), "utf-8")
        except Exception as e:  # disk full, file open in Excel, missing openpyxl…
            QMessageBox.warning(self, APP, f"Couldn't export: {e}")
            return
        self.ctx.toast(f"Exported to {p.name}.", "success")

    def copy_summary(self):
        QGuiApplication.clipboard().setText(io_formats.summary_text(self.board, self.ctx.store.tax))
        self.ctx.toast("Summary copied — paste it anywhere.", "success")

    # ---------------------------------------------------------------- prices
    def stop_worker(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(3000)
        self.worker = None
        self.refresh_btn.setEnabled(True)
        self.progress.setText("")

    def refresh_prices(self, only: set | None = None, quiet: bool = False):
        if self.demo or not self.board:
            return
        if self.worker and self.worker.isRunning():
            return
        invs = [i for i in self.board.investments if held_qty(i) > 0 and i.tag and (only is None or i.id in only)]
        if not invs:
            if not quiet:
                self.ctx.toast("Nothing to refresh — everything on this board is sold.", "info")
            return
        s = self.ctx.store.settings
        self.errors = []
        self.refreshing = self.board
        self.full_refresh = only is None
        self.worker = RefreshWorker([(i.id, i.tag) for i in invs], s["duration"], s["value_mode"])
        q = Qt.ConnectionType.QueuedConnection
        self.worker.progress.connect(lambda i, n, tag: self.progress.setText(f"Updating {i + 1} of {n}…"), q)
        self.worker.result.connect(self.on_price, q)
        self.worker.error.connect(self.on_price_error, q)
        self.worker.done.connect(self.on_refresh_done, q)
        self.refresh_btn.setEnabled(False)
        self.worker.start()

    def on_price(self, iid, price, volume):
        inv = self.refreshing.find(iid)
        if inv:
            inv.price, inv.volume = price, volume
            inv.updated = datetime.now().strftime("%Y-%m-%d %H:%M")

    def on_price_error(self, iid, msg):
        inv = self.refreshing.find(iid)
        self.errors.append((inv.name if inv else iid, msg))

    def on_refresh_done(self):
        b = self.refreshing
        self.refresh_btn.setEnabled(True)
        self.progress.setText("")
        now = datetime.now()
        if self.full_refresh:
            b.last_refresh = now.isoformat(timespec="seconds")
        self.snapshot(b, now)
        if self.board is b:
            self.save()
            self.render_header()
            self.model.refresh_all()
            self.size_columns()
            self.after_change()
        else:
            self.ctx.store.save()
        if self.errors:
            names = ", ".join(n for n, _ in self.errors[:4]) + ("…" if len(self.errors) > 4 else "")
            self.ctx.toast(f"Couldn't price {len(self.errors)} item(s): {names}. Edit them and pick the item "
                           "from search so the price tag is right.", "warn")
        elif self.full_refresh:
            self.ctx.toast(f"Prices updated for {b.name}.", "success")

    def snapshot(self, b: Board, now: datetime):
        priced = [i for i in b.investments if i.price is not None and held_qty(i) > 0]
        if not priced:
            return
        snap = {"t": now.isoformat(timespec="seconds"),
                "value": sum(market_value(i) for i in priced),
                "cost": sum(held_qty(i) * (i.cost_per or 0) for i in priced)}
        h = b.history
        if h and (now - datetime.fromisoformat(h[-1]["t"])).total_seconds() < 600:
            h[-1] = snap
        else:
            h.append(snap)
