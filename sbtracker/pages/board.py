"""A single board: overview dashboard and investments table."""
from __future__ import annotations

import csv
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
                               QLineEdit, QMenu, QMessageBox, QScrollArea, QStackedWidget, QTableWidget,
                               QVBoxLayout, QWidget)

from .. import charts, coflnet, theme
from ..dialogs import InvestmentDialog, SaleDialog
from ..models import (Board, Investment, held_qty, market_value, new_id, realized_pl, status_of, summarize_board,
                      total_cost, total_pl, unrealized_pl)
from ..net import ApiError
from ..util import fmt_coins, fmt_pct, fmt_qty, tone
from ..widgets import NumItem, Segmented, StatCard, button, color_dot, label
from .common import board_actions_menu

APP = "Skyblock Investment Tracker"
COLS = ["Item", "Held", "Cost ea.", "Invested", "Now", "Value", "Unrealized", "Realized", "Total P/L",
        "ROI", "Vol/day", "Status", "Bought"]
STALE_SECONDS = 15 * 60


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


class BoardPage(QWidget):
    home = Signal()
    changed = Signal()
    add_from_player = Signal(object)

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.board: Board | None = None
        self.worker: RefreshWorker | None = None
        self.errors: list[tuple[str, str]] = []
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
        self.refresh_btn = button("Refresh prices", "refresh", slot=lambda: self.refresh_prices())
        bl.addWidget(self.refresh_btn)
        self.add_btn = button("Add", "plus", "primary")
        self.add_menu = QMenu(self)
        self.add_menu.addAction(theme.icon("edit", theme.MUTED), "Add an item manually", self.add_investment)
        self.add_menu.addAction(theme.icon("box", theme.MUTED), "Add from player storage…",
                                lambda: self.add_from_player.emit(self.board))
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
        b.setSpacing(14)
        tabs_row = QHBoxLayout()
        self.tabs = Segmented([("Overview", "chart"), ("Investments", "list")])
        self.tabs.changed.connect(lambda i: self.stack.setCurrentIndex(i))
        tabs_row.addWidget(self.tabs)
        tabs_row.addStretch(1)
        self.refreshed_lbl = label("", "small")
        tabs_row.addWidget(self.refreshed_lbl)
        b.addLayout(tabs_row)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.build_overview())
        self.stack.addWidget(self.build_investments())
        b.addWidget(self.stack, 1)
        root.addWidget(body, 1)

        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(lambda: self.refresh_prices(quiet=True))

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
        self.notice = label("", "notice", wrap=True)
        self.notice.hide()
        v.addWidget(self.notice)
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
        self.filter_text.setPlaceholderText("Filter…")
        self.filter_text.addAction(theme.icon("search", theme.MUTED), QLineEdit.ActionPosition.LeadingPosition)
        self.filter_text.setMinimumWidth(220)
        self.filter_status = QComboBox()
        self.filter_status.addItems(["All", "Holding", "Partial", "Sold", "Missing cost"])
        self.filter_text.textChanged.connect(lambda *_: self.render_table())
        self.filter_status.currentIndexChanged.connect(lambda *_: self.render_table())
        bar.addWidget(self.filter_text)
        bar.addWidget(self.filter_status)
        bar.addStretch(1)
        self.sale_btn = button("Record sale", "dollar", slot=self.record_sale)
        self.edit_btn = button("Edit", "edit", slot=self.edit_investment)
        self.del_btn = button("Delete", "trash", "danger", icon_color=theme.RED, slot=self.delete_investment)
        self.csv_btn = button("Export CSV", "download", "ghost", slot=self.export_csv)
        for x in (self.sale_btn, self.edit_btn, self.del_btn, self.csv_btn):
            bar.addWidget(x)
        v.addLayout(bar)
        t = QTableWidget(0, len(COLS))
        t.setHorizontalHeaderLabels(COLS)
        t.setAlternatingRowColors(True)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.verticalHeader().setVisible(False)
        t.verticalHeader().setDefaultSectionSize(38)
        t.setShowGrid(False)
        t.setSortingEnabled(True)
        t.setWordWrap(False)
        hh = t.horizontalHeader()
        hh.setMinimumSectionSize(56)
        hh.setSortIndicator(0, Qt.SortOrder.AscendingOrder)
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in range(1, len(COLS)):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        t.doubleClicked.connect(lambda *_: self.edit_investment())
        t.itemSelectionChanged.connect(self.update_buttons)
        self.table = t
        v.addWidget(t, 1)
        self.empty = QWidget()
        el = QVBoxLayout(self.empty)
        el.addStretch(1)
        el.addWidget(label("Nothing on this board yet", "h3"), 0, Qt.AlignmentFlag.AlignHCenter)
        el.addWidget(label("Add items manually, or pull them straight from a player's storage.", "muted"), 0,
                     Qt.AlignmentFlag.AlignHCenter)
        er = QHBoxLayout()
        er.addStretch(1)
        er.addWidget(button("Add manually", "edit", slot=self.add_investment))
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
        self.filter_text.clear()
        self.filter_status.setCurrentIndex(0)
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
        if m > 0 and self.board and not getattr(self, "demo", False):
            self.auto_timer.start(m * 60_000)

    def go_home(self):
        self.stop_worker()
        self.auto_timer.stop()
        self.home.emit()

    def save(self):
        if not getattr(self, "demo", False):
            self.ctx.store.save()
        self.changed.emit()

    # ---------------------------------------------------------------- render
    def render_all(self):
        if not self.board:
            return
        b = self.board
        self.title.setText(b.name)
        self.subtitle.setText(b.subtitle)
        self.dot.setStyleSheet(f"background: {b.color}; border-radius: 6px;")
        self.star_btn.setIcon(theme.icon("star", theme.GOLD if b.favorite else theme.FAINT, 18, filled=b.favorite))
        self.star_btn.setToolTip("Remove from favorites" if b.favorite else "Add to favorites")
        self.render_overview()
        self.render_table()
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

    def render_overview(self):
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
        if s["missing_cost"]:
            n = s["missing_cost"]
            self.notice.setText(f"{n} item{'s have' if n != 1 else ' has'} no cost yet, so profit leaves "
                                f"{'them' if n != 1 else 'it'} out. Open Investments → filter “Missing cost” "
                                "to fill them in.")
            self.notice.show()
        else:
            self.notice.hide()
        self.pl_view.setChart(charts.pl_chart(s["pl_items"]))
        self.alloc_view.setChart(charts.alloc_chart(s["val_items"]))
        self.hist_view.setChart(charts.history_chart(self.board.history))

    def filtered(self) -> list[Investment]:
        text = self.filter_text.text().strip().lower()
        stat = self.filter_status.currentText()
        out = []
        for i in self.board.investments:
            if text and text not in f"{i.name} {i.tag} {i.notes} {i.source}".lower():
                continue
            if stat == "Missing cost":
                if i.cost_per is not None:
                    continue
            elif stat != "All" and status_of(i) != stat:
                continue
            out.append(i)
        return out

    def render_table(self):
        tax = self.ctx.store.tax
        t = self.table
        t.setSortingEnabled(False)
        rows = self.filtered()
        t.setRowCount(len(rows))
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        for r, i in enumerate(rows):
            inv_total = total_cost(i)
            un, re_ = unrealized_pl(i, tax), realized_pl(i, tax)
            tot = total_pl(i, tax)
            roi = (tot / inv_total * 100) if (tot is not None and inv_total) else None
            st = status_of(i)
            cost_txt = fmt_coins(i.cost_per) if i.cost_per is not None else "Add cost"
            cells = [
                (i.name, i.name.lower(), theme.rarity_color(i.rarity) if i.rarity else None, left),
                (f"{fmt_qty(held_qty(i))} / {fmt_qty(i.qty)}", held_qty(i), None, right),
                (cost_txt, i.cost_per, theme.AMBER if i.cost_per is None else None, right),
                (fmt_coins(inv_total), inv_total, None, right),
                (fmt_coins(i.price), i.price, None, right),
                (fmt_coins(market_value(i)), market_value(i), None, right),
                (fmt_coins(un, True) if un is not None else "—", un, theme.tone_color(tone(un)), right),
                (fmt_coins(re_, True) if re_ is not None else "—", re_, theme.tone_color(tone(re_)), right),
                (fmt_coins(tot, True) if tot is not None else "—", tot, theme.tone_color(tone(tot)), right),
                (fmt_pct(roi), roi, theme.tone_color(tone(roi)), right),
                (fmt_coins(i.volume) if i.volume is not None else "—", i.volume, None, right),
                (st, st, {"Holding": theme.BLUE, "Partial": theme.AMBER, "Sold": theme.FAINT}[st], left),
                (i.date or "—", i.date or "", theme.MUTED, left),
            ]
            for c, (txt, key, color, align) in enumerate(cells):
                it = NumItem(txt, key)
                it.setTextAlignment(align)
                if color:
                    it.setForeground(QBrush(QColor(color)))
                if c == 0:
                    it.setData(Qt.ItemDataRole.UserRole + 1, i.id)
                    tip = [f"Price tag: {i.tag}"]
                    if i.source:
                        tip.append(f"From: {i.source}")
                    if i.notes:
                        tip.append(i.notes)
                    it.setToolTip("\n".join(tip))
                if c == 4 and i.updated:
                    it.setToolTip(f"Updated {i.updated}")
                t.setItem(r, c, it)
        t.setSortingEnabled(True)
        has = bool(self.board.investments)
        self.table.setVisible(has)
        self.empty.setVisible(not has)
        self.update_buttons()

    def update_buttons(self):
        sel = self.table.currentRow() >= 0 and bool(self.table.selectedItems())
        for btn in (self.sale_btn, self.edit_btn, self.del_btn):
            btn.setEnabled(sel)

    # ---------------------------------------------------------------- actions
    def current_inv(self) -> Investment | None:
        r = self.table.currentRow()
        if r < 0 or self.table.item(r, 0) is None:
            return None
        return self.board.find(self.table.item(r, 0).data(Qt.ItemDataRole.UserRole + 1))

    def toggle_star(self):
        self.board.favorite = not self.board.favorite
        self.save()
        self.render_all()

    def show_board_menu(self):
        m = board_actions_menu(self, self.ctx, self.board, lambda: (self.render_all(), self.changed.emit()),
                               self.go_home)
        m.exec(self.more_btn.mapToGlobal(self.more_btn.rect().bottomLeft()))

    def add_investment(self):
        dlg = InvestmentDialog(self, self.ctx)
        if dlg.exec() and dlg.data:
            inv = Investment(id=new_id(), **dlg.data)
            self.board.investments.append(inv)
            self.save()
            self.render_all()
            self.tabs.set_index(1)
            self.stack.setCurrentIndex(1)
            self.refresh_prices(only={inv.id}, quiet=True)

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
            self.render_all()
            if tag_changed:
                self.refresh_prices(only={inv.id}, quiet=True)

    def record_sale(self):
        inv = self.current_inv()
        if not inv:
            return
        if held_qty(inv) <= 0:
            self.ctx.toast("Everything from this investment is already sold.", "info")
            return
        dlg = SaleDialog(self, inv, self.ctx.store.tax)
        if dlg.exec() and dlg.data:
            inv.sales.append(dlg.data)
            self.save()
            self.render_all()
            self.ctx.toast(f"Sale recorded for {inv.name}.", "success")

    def delete_investment(self):
        inv = self.current_inv()
        if not inv:
            return
        if QMessageBox.question(self, APP, f"Delete “{inv.name}” and its sales?") == QMessageBox.StandardButton.Yes:
            self.board.investments.remove(inv)
            self.save()
            self.render_all()

    def export_csv(self):
        safe = "".join(ch for ch in self.board.name if ch.isalnum() or ch in " -_").strip() or "board"
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", f"{safe}.csv", "CSV (*.csv)")
        if not path:
            return
        tax = self.ctx.store.tax
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["item", "tag", "qty_bought", "qty_held", "cost_each", "total_invested", "price_now",
                        "market_value_held", "unrealized_pl", "realized_pl", "bought", "source", "notes"])
            for i in self.board.investments:
                w.writerow([i.name, i.tag, i.qty, held_qty(i), i.cost_per, total_cost(i), i.price,
                            market_value(i), unrealized_pl(i, tax), realized_pl(i, tax), i.date, i.source, i.notes])
        self.ctx.toast(f"Exported to {Path(path).name}.", "success")

    # ---------------------------------------------------------------- prices
    def stop_worker(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(3000)
        self.worker = None
        self.refresh_btn.setEnabled(True)
        self.progress.setText("")

    def refresh_prices(self, only: set | None = None, quiet: bool = False):
        if getattr(self, "demo", False) or not self.board:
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
            self.render_all()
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
