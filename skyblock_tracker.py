#!/usr/bin/env python3
"""
Skyblock Investment Tracker  (PySide6 desktop app)

Track Hypixel Skyblock auction-house investments: what you bought, what you
sold, live profit/loss and a dashboard. Prices come from the free SkyCofl
(Coflnet) API - no Hypixel API key needed.

Prices provided by SkyCofl: https://sky.coflnet.com/data
"""
from __future__ import annotations

import csv
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from pathlib import Path

from PySide6.QtCharts import (QBarCategoryAxis, QBarSet, QChart, QChartView,
                              QDateTimeAxis, QLineSeries, QPieSeries,
                              QStackedBarSeries, QValueAxis)
from PySide6.QtCore import QDate, QDateTime, QMargins, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox,
                               QComboBox, QDateEdit, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
                               QPushButton, QScrollArea, QSpinBox, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

APP_NAME = "Skyblock Investment Tracker"
API_BASE = "https://sky.coflnet.com/api"
USER_AGENT = "SkyblockInvestmentTracker/1.0 (personal desktop app)"
REQUEST_GAP = 0.4  # seconds between API calls (Coflnet asks for sequential requests)

# ----------------------------------------------------------------------------
# Theme
# ----------------------------------------------------------------------------
BG, PANEL, CARD, CARD2 = "#0e1117", "#141923", "#1a2130", "#222b3f"
BORDER, TEXT, MUTED = "#2a3347", "#e7eaf1", "#8d96ab"
ACCENT, GREEN, RED, AMBER = "#5b8cff", "#3ddc97", "#ff5d73", "#ffb454"
PALETTE = ["#5b8cff", "#3ddc97", "#ffb454", "#c792ea", "#ff5d73",
           "#4dd0e1", "#f78fb3", "#a3e635", "#fbbf24", "#94a3b8"]

QSS = f"""
* {{ font-family: "Segoe UI","Inter","Helvetica Neue",Arial,sans-serif; font-size: 13px; color: {TEXT}; }}
QMainWindow, QDialog, #content {{ background: {BG}; }}
QLabel {{ background: transparent; }}
#sidebar {{ background: {PANEL}; border-right: 1px solid {BORDER}; }}
#logo {{ font-size: 18px; font-weight: 700; }}
#muted {{ color: {MUTED}; }}
#pageTitle {{ font-size: 24px; font-weight: 700; }}
QPushButton {{ background: {CARD2}; border: 1px solid {BORDER}; border-radius: 8px; padding: 8px 14px; }}
QPushButton:hover {{ background: #2b3650; }}
QPushButton:disabled {{ color: #5b6478; background: {CARD}; }}
QPushButton#primary {{ background: {ACCENT}; border: none; color: white; font-weight: 600; }}
QPushButton#primary:hover {{ background: #4a79ee; }}
QPushButton#primary:disabled {{ background: #2c3f6b; color: #8d9cc0; }}
QPushButton#danger {{ color: {RED}; }}
QPushButton#nav {{ text-align: left; background: transparent; border: none; padding: 11px 14px;
                  color: {MUTED}; font-size: 14px; border-radius: 8px; }}
QPushButton#nav:hover {{ background: {CARD}; color: {TEXT}; }}
QPushButton#nav:checked {{ background: {CARD2}; color: {TEXT}; font-weight: 600; }}
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QDateEdit, QComboBox {{
    background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px; padding: 7px 10px;
    selection-background-color: {ACCENT}; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QDateEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {BORDER};
    selection-background-color: {ACCENT}; outline: none; }}
QTableWidget, QListWidget {{ background: {CARD}; alternate-background-color: #1d2536;
    border: 1px solid {BORDER}; border-radius: 12px; gridline-color: transparent;
    selection-background-color: #29437f; outline: none; }}
QTableWidget::item {{ padding: 5px 4px; }}
QListWidget::item {{ padding: 7px 10px; }}
QListWidget::item:hover {{ background: {CARD2}; }}
QHeaderView::section {{ background: {PANEL}; color: {MUTED}; border: none;
    border-bottom: 1px solid {BORDER}; padding: 10px 4px; font-weight: 600; }}
#card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; }}
#cardTitle {{ color: {MUTED}; font-size: 12px; }}
#cardValue {{ font-size: 22px; font-weight: 700; }}
#cardSub {{ color: {MUTED}; font-size: 11px; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px;
    border: 1px solid {BORDER}; background: {PANEL}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QToolTip {{ background: {CARD2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
"""


# ----------------------------------------------------------------------------
# Formatting helpers
# ----------------------------------------------------------------------------
def fmt_coins(n, signed: bool = False) -> str:
    """1234567 -> '1.23M'."""
    if n is None:
        return "—"
    sign = "-" if n < 0 else ("+" if signed and n > 0 else "")
    a = abs(n)
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "k")):
        if a >= div:
            return f"{sign}{(a / div):.2f}".rstrip("0").rstrip(".") + suf
    s = f"{a:,.2f}".rstrip("0").rstrip(".")
    return f"{sign}{s or '0'}"


def fmt_pct(p, signed: bool = True) -> str:
    if p is None:
        return "—"
    return f"{p:+.1f}%" if signed else f"{p:.1f}%"


def parse_coins(text: str) -> float:
    """Accepts '45m', '1.2b', '250k', '1,500,000'."""
    t = str(text).strip().lower().replace(",", "").replace("_", "").replace(" ", "")
    if not t:
        raise ValueError("empty")
    mult = 1.0
    if t[-1] in "kmbt":
        mult = {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12}[t[-1]]
        t = t[:-1]
    return float(t) * mult


def tone(v) -> str | None:
    if v is None or abs(v) < 1e-9:
        return None
    return "pos" if v > 0 else "neg"


def tone_color(t: str | None) -> str:
    return {"pos": GREEN, "neg": RED}.get(t, TEXT)


def pick_unit(maxabs: float):
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if maxabs >= div:
            return div, suf
    return 1.0, ""


# ----------------------------------------------------------------------------
# Data model
# ----------------------------------------------------------------------------
@dataclass
class Investment:
    id: str
    name: str
    tag: str
    qty: float
    cost_per: float
    date: str = ""
    notes: str = ""
    sales: list = field(default_factory=list)  # [{"qty","price","date"}]
    price: float | None = None      # cached market price (per unit)
    volume: float | None = None     # cached average daily sales volume
    updated: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "Investment":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})


def sold_qty(i: Investment) -> float:
    return sum(s["qty"] for s in i.sales)


def held_qty(i: Investment) -> float:
    return max(i.qty - sold_qty(i), 0)


def total_cost(i: Investment) -> float:
    return i.qty * i.cost_per


def realized_pl(i: Investment, tax: float) -> float:
    return sum(s["qty"] * (s["price"] * (1 - tax) - i.cost_per) for s in i.sales)


def market_value(i: Investment) -> float | None:
    return None if i.price is None else held_qty(i) * i.price


def unrealized_pl(i: Investment, tax: float) -> float | None:
    if i.price is None:
        return None
    return held_qty(i) * (i.price * (1 - tax) - i.cost_per)


def status_of(i: Investment) -> str:
    s, q = sold_qty(i), i.qty
    if s <= 0:
        return "Holding"
    return "Sold" if s >= q else "Partial"


def data_dir() -> Path:
    override = os.environ.get("SKYBLOCK_TRACKER_DATA")
    if override:
        return Path(override)
    base = os.environ.get("APPDATA") or os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "SkyblockTracker"


DEFAULT_SETTINGS = {
    "duration": "month",       # day | week | month | full
    "value_mode": "average",   # average | median | latest
    "tax": 0.0,                # % taken off when selling (AH fees), 0-25
    "refresh_on_start": True,
    "auto_minutes": 0,         # 0 = off
    "last_refresh": "",
}


class Store:
    def __init__(self):
        self.dir = data_dir()
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "data.json"
        self.investments: list[Investment] = []
        self.settings = dict(DEFAULT_SETTINGS)
        self.history: list[dict] = []
        self.load()

    @property
    def tax(self) -> float:
        return float(self.settings.get("tax", 0)) / 100.0

    def load(self):
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text("utf-8"))
        except Exception:
            self.path.replace(self.dir / "data.corrupt.json")  # keep it, start fresh
            return
        self.settings.update(raw.get("settings", {}))
        self.history = raw.get("history", [])
        self.investments = [Investment.from_dict(d) for d in raw.get("investments", [])]

    def save(self):
        raw = {"version": 1, "settings": self.settings, "history": self.history[-3000:],
               "investments": [asdict(i) for i in self.investments]}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(raw, indent=2), "utf-8")
        tmp.replace(self.path)

    def find(self, iid: str) -> Investment | None:
        return next((i for i in self.investments if i.id == iid), None)


# ----------------------------------------------------------------------------
# Coflnet API
# ----------------------------------------------------------------------------
class ApiError(Exception):
    pass


def http_json(path: str, timeout: float = 20, retries: int = 3):
    url = API_BASE + path
    for attempt in range(retries):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429:  # rate limited -> wait as told, then retry
                try:
                    wait = float(e.headers.get("Retry-After", "5"))
                except ValueError:
                    wait = 5.0
                time.sleep(min(wait, 30))
                continue
            if e.code == 404:
                raise ApiError("Item not found on Coflnet (check the item tag)")
            raise ApiError(f"HTTP {e.code}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt == retries - 1:
                raise ApiError(f"Network error: {e}")
            time.sleep(1.5)
        except json.JSONDecodeError:
            raise ApiError("Unexpected response from Coflnet")
    raise ApiError("Rate limited by Coflnet - try again in a minute")


def fetch_history(tag: str, duration: str):
    return http_json(f"/item/price/{urllib.parse.quote(tag, safe='')}/history/{duration}")


def search_items(term: str):
    data = http_json(f"/item/search/{urllib.parse.quote(term, safe='')}", timeout=8, retries=1)
    out = []
    if isinstance(data, list):
        for d in data:
            if isinstance(d, dict):
                name = d.get("name") or d.get("text") or d.get("itemName")
                tag = d.get("tag") or d.get("id") or d.get("itemTag")
                if name and tag:
                    out.append((str(name), str(tag)))
    return out


def summarize(entries, mode: str):
    """-> (price, avg_daily_volume) from Coflnet history entries, or (None, None)."""
    rows = []
    for e in entries if isinstance(entries, list) else []:
        if not isinstance(e, dict):
            continue
        avg = e.get("avg", e.get("average", e.get("price")))
        if avg is None:
            continue
        t = str(e.get("time") or e.get("timestamp") or "")
        rows.append((t, float(avg), float(e.get("volume") or 0)))
    if not rows:
        return None, None
    rows.sort(key=lambda r: r[0])
    if mode == "latest":
        price = rows[-1][1]
    elif mode == "median":
        price = statistics.median(r[1] for r in rows)
    else:  # volume-weighted average
        vol = sum(r[2] for r in rows)
        price = sum(r[1] * r[2] for r in rows) / vol if vol > 0 else statistics.fmean(r[1] for r in rows)
    per_day = defaultdict(float)
    for t, _, v in rows:
        per_day[t[:10]] += v
    return price, sum(per_day.values()) / len(per_day)


_THREADS: set = set()  # keep worker threads alive until they finish


def start_thread(th: QThread):
    _THREADS.add(th)
    th.finished.connect(lambda t=th: _THREADS.discard(t))
    th.start()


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
                    cache[tag] = summarize(fetch_history(tag, self.duration), self.mode)
                except ApiError as e:
                    cache[tag] = e
                time.sleep(REQUEST_GAP)
            r = cache[tag]
            if isinstance(r, Exception):
                self.error.emit(iid, str(r))
            elif r[0] is None:
                self.error.emit(iid, "No price data returned for this tag")
            else:
                self.result.emit(iid, r[0], r[1])
        self.done.emit()


class SearchWorker(QThread):
    found = Signal(int, list)
    failed = Signal(int, str)

    def __init__(self, seq, term):
        super().__init__()
        self.seq, self.term = seq, term

    def run(self):
        try:
            self.found.emit(self.seq, search_items(self.term))
        except ApiError as e:
            self.failed.emit(self.seq, str(e))


# ----------------------------------------------------------------------------
# Small widgets
# ----------------------------------------------------------------------------
class Card(QFrame):
    def __init__(self, title: str):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(3)
        self.t = QLabel(title)
        self.t.setObjectName("cardTitle")
        self.v = QLabel("—")
        self.v.setObjectName("cardValue")
        self.s = QLabel("")
        self.s.setObjectName("cardSub")
        for w in (self.t, self.v, self.s):
            lay.addWidget(w)

    def set(self, value: str, sub: str = "", t: str | None = None):
        self.v.setText(value)
        self.s.setText(sub)
        self.v.setStyleSheet(f"color: {tone_color(t)};")


class NumItem(QTableWidgetItem):
    """Table cell that sorts by a numeric key instead of its text."""

    def __init__(self, text: str, key=None):
        super().__init__(text)
        self.key = key

    def __lt__(self, other):
        a, b = self.key, getattr(other, "key", None)
        if a is None and b is None:
            return self.text() < other.text()
        if a is None:
            return True
        if b is None:
            return False
        return a < b


def muted_label(text: str) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName("muted")
    return lb


# ----------------------------------------------------------------------------
# Charts
# ----------------------------------------------------------------------------
def base_chart(title: str) -> QChart:
    ch = QChart()
    ch.setTitle(title)
    ch.setTitleBrush(QBrush(QColor(TEXT)))
    f = ch.titleFont()
    f.setPointSize(11)
    f.setBold(True)
    ch.setTitleFont(f)
    ch.setBackgroundBrush(QBrush(QColor(CARD)))
    ch.setBackgroundPen(QPen(QColor(BORDER)))
    ch.setBackgroundRoundness(12)
    ch.setAnimationOptions(QChart.AnimationOption.NoAnimation)
    ch.legend().setLabelColor(QColor(MUTED))
    ch.setMargins(QMargins(8, 8, 8, 8))
    return ch


def style_axis(ax):
    ax.setLabelsColor(QColor(MUTED))
    ax.setGridLineColor(QColor(BORDER))
    ax.setLinePenColor(QColor(BORDER))
    ax.setTitleBrush(QBrush(QColor(MUTED)))


def build_pl_chart(items) -> QChart:
    ch = base_chart("Profit / loss by item")
    if not items:
        ch.setTitle("Profit / loss by item — nothing to show yet")
        return ch
    div, suf = pick_unit(max(abs(v) for _, v in items))
    pos, neg = QBarSet("Profit"), QBarSet("Loss")
    pos.setColor(QColor(GREEN))
    neg.setColor(QColor(RED))
    pos.setBorderColor(QColor(GREEN))
    neg.setBorderColor(QColor(RED))
    cats = []
    for name, v in items:
        cats.append(name if len(name) <= 16 else name[:15] + "…")
        pos.append(v / div if v > 0 else 0.0)
        neg.append(v / div if v < 0 else 0.0)
    series = QStackedBarSeries()
    series.append(pos)
    series.append(neg)
    ch.addSeries(series)
    ax = QBarCategoryAxis()
    ax.append(cats)
    ax.setLabelsAngle(-35)
    style_axis(ax)
    ch.addAxis(ax, Qt.AlignmentFlag.AlignBottom)
    series.attachAxis(ax)
    ay = QValueAxis()
    ay.setLabelFormat("%.1f")
    ay.setTitleText(f"coins ({suf})" if suf else "coins")
    style_axis(ay)
    ch.addAxis(ay, Qt.AlignmentFlag.AlignLeft)
    series.attachAxis(ay)
    ay.applyNiceNumbers()
    ch.legend().setVisible(False)
    return ch


def build_alloc_chart(items) -> QChart:
    ch = base_chart("Portfolio allocation")
    items = [(n, v) for n, v in items if v > 0]
    if not items:
        ch.setTitle("Portfolio allocation — nothing held yet")
        return ch
    items.sort(key=lambda x: -x[1])
    if len(items) > 8:
        items = items[:8] + [("Other", sum(v for _, v in items[8:]))]
    total = sum(v for _, v in items)
    series = QPieSeries()
    series.setHoleSize(0.52)
    for i, (n, v) in enumerate(items):
        sl = series.append(f"{n if len(n) < 24 else n[:23] + '…'}  ·  {v / total * 100:.0f}%", v)
        sl.setBrush(QBrush(QColor(PALETTE[i % len(PALETTE)])))
        sl.setBorderColor(QColor(CARD))
    ch.addSeries(series)
    ch.legend().setAlignment(Qt.AlignmentFlag.AlignRight)
    return ch


def build_history_chart(hist) -> QChart:
    ch = base_chart("Portfolio value over time")
    pts = hist[-300:]
    if not pts:
        ch.setTitle("Portfolio value over time — refresh prices to start tracking")
        return ch
    div, suf = pick_unit(max(max(p["value"], p["cost"]) for p in pts))
    vs, cs = QLineSeries(), QLineSeries()
    vs.setName("Market value")
    cs.setName("Cost of held items")
    vs.setPen(QPen(QColor(ACCENT), 2.6))
    cs.setPen(QPen(QColor(AMBER), 2.0, Qt.PenStyle.DashLine))
    vs.setPointsVisible(True)
    xs, ys = [], []
    for p in pts:
        ms = datetime.fromisoformat(p["t"]).timestamp() * 1000
        vs.append(ms, p["value"] / div)
        cs.append(ms, p["cost"] / div)
        xs.append(ms)
        ys += [p["value"] / div, p["cost"] / div]
    ch.addSeries(vs)
    ch.addSeries(cs)
    ax = QDateTimeAxis()
    ax.setFormat("dd MMM HH:mm")
    ax.setTickCount(6)
    lo, hi = min(xs), max(xs)
    if hi - lo < 3600_000:
        lo, hi = lo - 1800_000, hi + 1800_000
    ax.setRange(QDateTime.fromMSecsSinceEpoch(int(lo)), QDateTime.fromMSecsSinceEpoch(int(hi)))
    style_axis(ax)
    ay = QValueAxis()
    ymin, ymax = min(ys), max(ys)
    pad = (ymax - ymin) * 0.15 or max(ymax * 0.05, 1)
    ay.setRange(max(0.0, ymin - pad), ymax + pad)
    ay.setLabelFormat("%.1f")
    ay.setTitleText(f"coins ({suf})" if suf else "coins")
    style_axis(ay)
    ch.addAxis(ax, Qt.AlignmentFlag.AlignBottom)
    ch.addAxis(ay, Qt.AlignmentFlag.AlignLeft)
    for s in (vs, cs):
        s.attachAxis(ax)
        s.attachAxis(ay)
    return ch


def chart_view(min_h: int) -> QChartView:
    v = QChartView()
    v.setRenderHint(QPainter.RenderHint.Antialiasing)
    v.setMinimumHeight(min_h)
    v.setStyleSheet("background: transparent; border: none;")
    return v


# ----------------------------------------------------------------------------
# Dialogs
# ----------------------------------------------------------------------------
class InvestmentDialog(QDialog):
    def __init__(self, parent, inv: Investment | None = None):
        super().__init__(parent)
        self.inv = inv
        self.sales = [dict(s) for s in inv.sales] if inv else []
        self.data: dict | None = None
        self.seq = 0
        self.setWindowTitle("Edit investment" if inv else "Add investment")
        self.setMinimumWidth(560)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(muted_label("Find an item (searches the Coflnet item database)"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Start typing, e.g.  Hyperion,  Paladin Mineral Helmet Skin,  Fading Rainbow Rune")
        self.results = QListWidget()
        self.results.setMaximumHeight(130)
        self.search_status = muted_label("")
        lay.addWidget(self.search)
        lay.addWidget(self.results)
        lay.addWidget(self.search_status)

        form = QFormLayout()
        form.setSpacing(10)
        self.name = QLineEdit()
        self.tag = QLineEdit()
        self.tag.setPlaceholderText("auto-filled from search (e.g. HYPERION)")
        self.qty = QSpinBox()
        self.qty.setRange(1, 2_000_000_000)
        self.cost = QLineEdit()
        self.cost.setPlaceholderText("per item, e.g. 45m  /  1.2b  /  250k")
        self.total_lbl = muted_label("")
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")
        self.date.setDate(QDate.currentDate())
        self.notes = QPlainTextEdit()
        self.notes.setFixedHeight(64)
        form.addRow("Item name", self.name)
        form.addRow("Coflnet tag", self.tag)
        form.addRow("Quantity bought", self.qty)
        form.addRow("Cost each", self.cost)
        form.addRow("", self.total_lbl)
        form.addRow("Purchase date", self.date)
        form.addRow("Notes", self.notes)
        lay.addLayout(form)

        if inv:
            self.name.setText(inv.name)
            self.tag.setText(inv.tag)
            self.qty.setValue(int(inv.qty))
            self.cost.setText(f"{inv.cost_per:.2f}".rstrip("0").rstrip("."))
            if inv.date:
                self.date.setDate(QDate.fromString(inv.date, "yyyy-MM-dd"))
            self.notes.setPlainText(inv.notes)
            lay.addWidget(muted_label("Sales"))
            self.sales_tbl = QTableWidget(0, 3)
            self.sales_tbl.setHorizontalHeaderLabels(["Date", "Qty sold", "Price each"])
            self.sales_tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            self.sales_tbl.verticalHeader().setVisible(False)
            self.sales_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.sales_tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.sales_tbl.setMinimumHeight(110)
            self.sales_tbl.setMaximumHeight(150)
            lay.addWidget(self.sales_tbl)
            rm = QPushButton("Remove selected sale")
            rm.clicked.connect(self.remove_sale)
            lay.addWidget(rm, alignment=Qt.AlignmentFlag.AlignLeft)
            self.fill_sales()

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.validate)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(350)
        self.timer.timeout.connect(self.run_search)
        self.search.textChanged.connect(lambda: self.timer.start())
        self.results.itemClicked.connect(self.pick)
        self.qty.valueChanged.connect(self.update_total)
        self.cost.textChanged.connect(self.update_total)
        self.update_total()

    # --- search ---------------------------------------------------------
    def run_search(self):
        term = self.search.text().strip()
        self.seq += 1
        if len(term) < 2:
            self.results.clear()
            self.search_status.setText("")
            return
        self.search_status.setText("Searching…")
        w = SearchWorker(self.seq, term)
        w.found.connect(self.on_found)
        w.failed.connect(self.on_failed)
        start_thread(w)

    def on_found(self, seq, items):
        if seq != self.seq:
            return
        self.results.clear()
        for name, tag in items[:40]:
            it = QListWidgetItem(f"{name}    ·    {tag}")
            it.setData(Qt.ItemDataRole.UserRole, (name, tag))
            self.results.addItem(it)
        self.search_status.setText(f"{len(items)} result(s) — click one to fill in the fields" if items
                                   else "No matches. You can type the name and tag manually below.")

    def on_failed(self, seq, msg):
        if seq == self.seq:
            self.search_status.setText(f"Search unavailable ({msg}). Type the name and tag manually below.")

    def pick(self, item):
        name, tag = item.data(Qt.ItemDataRole.UserRole)
        self.name.setText(name)
        self.tag.setText(tag)

    # --- sales ----------------------------------------------------------
    def fill_sales(self):
        t = self.sales_tbl
        t.setRowCount(len(self.sales))
        for r, s in enumerate(self.sales):
            for c, txt in enumerate((s.get("date", ""), f"{s['qty']:g}", fmt_coins(s["price"]))):
                t.setItem(r, c, QTableWidgetItem(txt))

    def remove_sale(self):
        r = self.sales_tbl.currentRow()
        if r >= 0:
            del self.sales[r]
            self.fill_sales()

    # --- misc -----------------------------------------------------------
    def update_total(self):
        try:
            self.total_lbl.setText(f"Total cost: {fmt_coins(self.qty.value() * parse_coins(self.cost.text()))} coins")
        except ValueError:
            self.total_lbl.setText("")

    def validate(self):
        name = self.name.text().strip()
        tag = self.tag.text().strip() or name.replace(" ", "_")
        if not name:
            return QMessageBox.warning(self, APP_NAME, "Please enter or search for an item.")
        try:
            cost = parse_coins(self.cost.text())
            if cost < 0:
                raise ValueError
        except ValueError:
            return QMessageBox.warning(self, APP_NAME, "Cost each isn't a valid number (try 45m, 1.2b, 250k).")
        sold = sum(s["qty"] for s in self.sales)
        if self.qty.value() < sold:
            return QMessageBox.warning(self, APP_NAME, f"You've recorded {sold:g} sold — quantity can't be lower than that.")
        self.data = dict(name=name, tag=tag, qty=self.qty.value(), cost_per=cost,
                         date=self.date.date().toString("yyyy-MM-dd"),
                         notes=self.notes.toPlainText().strip(), sales=self.sales)
        self.accept()


class SaleDialog(QDialog):
    def __init__(self, parent, inv: Investment, tax: float):
        super().__init__(parent)
        self.inv, self.tax, self.data = inv, tax, None
        held = int(held_qty(inv))
        self.setWindowTitle(f"Record sale — {inv.name}")
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(muted_label(f"You hold {held:g} × {inv.name}, bought at {fmt_coins(inv.cost_per)} each."))
        form = QFormLayout()
        form.setSpacing(10)
        self.qty = QSpinBox()
        self.qty.setRange(1, max(held, 1))
        self.qty.setValue(max(held, 1))
        self.price = QLineEdit()
        self.price.setPlaceholderText("sold for (each), e.g. 60m")
        if inv.price:
            self.price.setText(f"{inv.price:.0f}")
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")
        self.date.setDate(QDate.currentDate())
        self.preview = QLabel("")
        form.addRow("Quantity sold", self.qty)
        form.addRow("Sold for (each)", self.price)
        form.addRow("Sale date", self.date)
        form.addRow("", self.preview)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.validate)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.qty.valueChanged.connect(self.update_preview)
        self.price.textChanged.connect(self.update_preview)
        self.update_preview()

    def update_preview(self):
        try:
            p = parse_coins(self.price.text())
        except ValueError:
            self.preview.setText("")
            return
        q = self.qty.value()
        pl = q * (p * (1 - self.tax) - self.inv.cost_per)
        pct = pl / (q * self.inv.cost_per) * 100 if self.inv.cost_per else None
        col = tone_color(tone(pl))
        self.preview.setText(f"Proceeds {fmt_coins(q * p)}  →  profit "
                             f"<b style='color:{col}'>{fmt_coins(pl, True)}</b> ({fmt_pct(pct)})")

    def validate(self):
        try:
            p = parse_coins(self.price.text())
            if p < 0:
                raise ValueError
        except ValueError:
            return QMessageBox.warning(self, APP_NAME, "Sale price isn't a valid number (try 60m, 1.5b, 250k).")
        self.data = {"qty": self.qty.value(), "price": p, "date": self.date.date().toString("yyyy-MM-dd")}
        self.accept()


# ----------------------------------------------------------------------------
# Main window
# ----------------------------------------------------------------------------
COLS = ["Item", "Held", "Cost ea.", "Invested", "Now", "Value",
        "Unrealized", "Realized", "Total P/L", "ROI", "Vol/day", "Status", "Bought"]
DURATIONS = [("Day", "day"), ("Week", "week"), ("Month (recommended)", "month"), ("Full history", "full")]
MODES = [("Average price over the window", "average"), ("Median price over the window", "median"),
         ("Latest data point", "latest")]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.store = Store()
        self.worker: RefreshWorker | None = None
        self.errors: list[tuple[str, str]] = []
        self.refresh_buttons: list[QPushButton] = []
        self.setWindowTitle(APP_NAME)
        self.resize(1380, 880)
        self.setMinimumSize(1100, 700)

        root = QWidget()
        root.setObjectName("content")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self.build_sidebar())
        self.stack = QStackedWidget()
        h.addWidget(self.stack, 1)
        self.stack.addWidget(self.build_dashboard())
        self.stack.addWidget(self.build_investments())
        self.stack.addWidget(self.build_settings())

        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(lambda: self.refresh_prices())
        self.setup_timer()
        self.render_all()
        if self.store.settings.get("refresh_on_start") and self.store.investments:
            QTimer.singleShot(500, lambda: self.refresh_prices())

    # ------------------------------------------------------------------ UI
    def build_sidebar(self) -> QWidget:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(224)
        v = QVBoxLayout(side)
        v.setContentsMargins(14, 20, 14, 16)
        v.setSpacing(6)
        logo = QLabel("◆ SB Tracker")
        logo.setObjectName("logo")
        v.addWidget(logo)
        v.addWidget(muted_label("Skyblock investments"))
        v.addSpacing(16)
        self.nav_group = QButtonGroup(self)
        for i, name in enumerate(("Dashboard", "Investments", "Settings")):
            b = QPushButton(("▦  ", "☰  ", "⚙  ")[i] + name)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.nav_group.addButton(b, i)
            v.addWidget(b)
        self.nav_group.button(0).setChecked(True)
        self.nav_group.idClicked.connect(lambda i: self.stack.setCurrentIndex(i))
        v.addStretch(1)
        self.status = muted_label("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        btn = QPushButton("↻  Refresh prices")
        btn.setObjectName("primary")
        btn.clicked.connect(lambda: self.refresh_prices())
        self.refresh_buttons.append(btn)
        v.addWidget(btn)
        credit = QLabel('<a style="color:#8d96ab" href="https://sky.coflnet.com/data">Prices provided by SkyCofl</a>')
        credit.setOpenExternalLinks(True)
        credit.setObjectName("muted")
        v.addWidget(credit, alignment=Qt.AlignmentFlag.AlignHCenter)
        return side

    def page_header(self, title: str, sub: QLabel | None = None):
        head = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        t = QLabel(title)
        t.setObjectName("pageTitle")
        col.addWidget(t)
        if sub is not None:
            col.addWidget(sub)
        head.addLayout(col)
        head.addStretch(1)
        return head

    def build_dashboard(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        inner = QWidget()
        inner.setObjectName("content")
        scroll.setWidget(inner)
        v = QVBoxLayout(inner)
        v.setContentsMargins(28, 24, 28, 24)
        v.setSpacing(16)

        self.dash_sub = muted_label("")
        head = self.page_header("Dashboard", self.dash_sub)
        add = QPushButton("＋  Add investment")
        add.setObjectName("primary")
        add.clicked.connect(self.add_investment)
        head.addWidget(add)
        v.addLayout(head)

        row = QHBoxLayout()
        row.setSpacing(12)
        self.cards = {}
        for key, title in (("invested", "Total invested"), ("value", "Portfolio value"),
                           ("unreal", "Unrealized P/L"), ("real", "Realized P/L"),
                           ("total", "Total profit"), ("roi", "ROI")):
            c = Card(title)
            self.cards[key] = c
            row.addWidget(c)
        v.addLayout(row)

        mid = QHBoxLayout()
        mid.setSpacing(12)
        self.pl_view = chart_view(330)
        self.alloc_view = chart_view(330)
        mid.addWidget(self.pl_view, 3)
        mid.addWidget(self.alloc_view, 2)
        v.addLayout(mid)
        self.hist_view = chart_view(280)
        v.addWidget(self.hist_view)
        v.addStretch(1)
        return page

    def build_investments(self) -> QWidget:
        page = QWidget()
        page.setObjectName("content")
        v = QVBoxLayout(page)
        v.setContentsMargins(28, 24, 28, 24)
        v.setSpacing(14)
        self.inv_sub = muted_label("")
        v.addLayout(self.page_header("Investments", self.inv_sub))

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.filter_text = QLineEdit()
        self.filter_text.setPlaceholderText("Search…")
        self.filter_text.setMinimumWidth(240)
        self.filter_status = QComboBox()
        self.filter_status.addItems(["All", "Holding", "Partial", "Sold"])
        self.filter_text.textChanged.connect(lambda: self.render_table())
        self.filter_status.currentIndexChanged.connect(lambda: self.render_table())
        bar.addWidget(self.filter_text)
        bar.addWidget(self.filter_status)
        bar.addStretch(1)
        for text, slot, obj in (("＋  Add", self.add_investment, "primary"), ("$  Record sale", self.record_sale, ""),
                                ("✎  Edit", self.edit_investment, ""), ("🗑  Delete", self.delete_investment, "danger"),
                                ("⭳  Export CSV", self.export_csv, "")):
            b = QPushButton(text)
            if obj:
                b.setObjectName(obj)
            b.clicked.connect(slot)
            bar.addWidget(b)
        rb = QPushButton("↻  Refresh")
        rb.clicked.connect(lambda: self.refresh_prices())
        self.refresh_buttons.append(rb)
        bar.addWidget(rb)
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
        hh = t.horizontalHeader()
        hh.setMinimumSectionSize(60)
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in range(1, len(COLS)):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        t.doubleClicked.connect(lambda *_: self.edit_investment())
        self.table = t
        v.addWidget(t, 1)
        return page

    def build_settings(self) -> QWidget:
        page = QWidget()
        page.setObjectName("content")
        v = QVBoxLayout(page)
        v.setContentsMargins(28, 24, 28, 24)
        v.setSpacing(14)
        v.addLayout(self.page_header("Settings"))
        card = QFrame()
        card.setObjectName("card")
        card.setMaximumWidth(720)
        form = QFormLayout(card)
        form.setContentsMargins(22, 20, 22, 20)
        form.setVerticalSpacing(14)
        s = self.store.settings

        self.set_duration = QComboBox()
        for txt, val in DURATIONS:
            self.set_duration.addItem(txt, val)
        self.set_duration.setCurrentIndex(max(0, self.set_duration.findData(s["duration"])))
        self.set_mode = QComboBox()
        for txt, val in MODES:
            self.set_mode.addItem(txt, val)
        self.set_mode.setCurrentIndex(max(0, self.set_mode.findData(s["value_mode"])))
        self.set_tax = QDoubleSpinBox()
        self.set_tax.setRange(0, 25)
        self.set_tax.setSingleStep(0.5)
        self.set_tax.setSuffix(" %")
        self.set_tax.setValue(float(s["tax"]))
        self.set_start = QCheckBox("Refresh prices when the app starts")
        self.set_start.setChecked(bool(s["refresh_on_start"]))
        self.set_auto = QComboBox()
        for txt, val in (("Off", 0), ("Every 15 minutes", 15), ("Every 30 minutes", 30), ("Every hour", 60)):
            self.set_auto.addItem(txt, val)
        self.set_auto.setCurrentIndex(max(0, self.set_auto.findData(s["auto_minutes"])))

        form.addRow("Price window", self.set_duration)
        form.addRow("Valuation method", self.set_mode)
        form.addRow("Sell fees / tax", self.set_tax)
        form.addRow("", self.set_start)
        form.addRow("Auto-refresh", self.set_auto)
        v.addWidget(card)
        v.addWidget(muted_label("Price window/method decide how 'Price now' is calculated from Coflnet's history. "
                                "Sell fees are subtracted from profit calculations (set 0 to ignore fees)."))
        folder = QPushButton("Open data folder")
        folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.store.dir))))
        v.addWidget(folder, alignment=Qt.AlignmentFlag.AlignLeft)
        v.addWidget(muted_label(f"Your data is saved locally in {self.store.dir}"))
        v.addStretch(1)

        self.set_duration.currentIndexChanged.connect(lambda: self.settings_changed(reprice=True))
        self.set_mode.currentIndexChanged.connect(lambda: self.settings_changed(reprice=True))
        self.set_tax.valueChanged.connect(lambda: self.settings_changed())
        self.set_start.toggled.connect(lambda: self.settings_changed())
        self.set_auto.currentIndexChanged.connect(lambda: self.settings_changed())
        return page

    # ---------------------------------------------------------- settings/timer
    def settings_changed(self, reprice: bool = False):
        s = self.store.settings
        s["duration"] = self.set_duration.currentData()
        s["value_mode"] = self.set_mode.currentData()
        s["tax"] = self.set_tax.value()
        s["refresh_on_start"] = self.set_start.isChecked()
        s["auto_minutes"] = self.set_auto.currentData()
        self.store.save()
        self.setup_timer()
        self.render_all()
        if reprice and self.store.investments:
            self.refresh_prices()

    def setup_timer(self):
        m = int(self.store.settings.get("auto_minutes", 0))
        self.auto_timer.stop()
        if m > 0:
            self.auto_timer.start(m * 60_000)

    def set_status(self, text: str):
        self.status.setText(text)

    def set_busy(self, busy: bool):
        for b in self.refresh_buttons:
            b.setEnabled(not busy)

    # --------------------------------------------------------------- compute
    def compute(self) -> dict:
        tax = self.store.tax
        invs = self.store.investments
        invested = sum(total_cost(i) for i in invs)
        value = sum(market_value(i) or 0 for i in invs)
        unreal = sum(unrealized_pl(i, tax) or 0 for i in invs)
        real = sum(realized_pl(i, tax) for i in invs)
        held_cost_priced = sum(held_qty(i) * i.cost_per for i in invs if i.price is not None)
        missing = sum(1 for i in invs if held_qty(i) > 0 and i.price is None)
        n_sales = sum(len(i.sales) for i in invs)
        total = unreal + real
        by_name_pl, by_name_val = defaultdict(float), defaultdict(float)
        for i in invs:
            if i.sales or i.price is not None:
                by_name_pl[i.name] += realized_pl(i, tax) + (unrealized_pl(i, tax) or 0)
            by_name_val[i.name] += market_value(i) or 0
        return dict(invested=invested, value=value, unreal=unreal, real=real, total=total,
                    roi=(total / invested * 100) if invested else None, missing=missing,
                    n=len(invs), n_sales=n_sales, held_cost=held_cost_priced,
                    held_cost_all=sum(held_qty(i) * i.cost_per for i in invs),
                    pl_items=sorted(by_name_pl.items(), key=lambda x: -x[1]),
                    val_items=list(by_name_val.items()))

    # ---------------------------------------------------------------- render
    def render_all(self):
        self.render_dashboard()
        self.render_table()

    def render_dashboard(self):
        c = self.compute()
        cards = self.cards
        cards["invested"].set(fmt_coins(c["invested"]), f"{c['n']} investment{'s' if c['n'] != 1 else ''}")
        sub = f"{c['missing']} without a price" if c["missing"] else "at market price"
        cards["value"].set(fmt_coins(c["value"]), sub)
        up = (c["unreal"] / c["held_cost"] * 100) if c["held_cost"] else None
        cards["unreal"].set(fmt_coins(c["unreal"], True), f"{fmt_pct(up)} on held items" if up is not None else "",
                            tone(c["unreal"]))
        cards["real"].set(fmt_coins(c["real"], True), f"{c['n_sales']} sale{'s' if c['n_sales'] != 1 else ''} recorded",
                          tone(c["real"]))
        cards["total"].set(fmt_coins(c["total"], True), "realized + unrealized", tone(c["total"]))
        cards["roi"].set(fmt_pct(c["roi"]) if c["roi"] is not None else "—", "on total invested", tone(c["roi"]))

        pl = c["pl_items"]
        if len(pl) > 12:
            pl = pl[:6] + pl[-6:]
        self.pl_view.setChart(build_pl_chart(pl))
        self.alloc_view.setChart(build_alloc_chart(c["val_items"]))
        self.hist_view.setChart(build_history_chart(self.store.history))

        lr = self.store.settings.get("last_refresh")
        when = datetime.fromisoformat(lr).strftime("%d %b, %H:%M") if lr else "never"
        dur = dict((v, k) for k, v in DURATIONS)[self.store.settings["duration"]].split(" ")[0].lower()
        self.dash_sub.setText(f"Prices last refreshed: {when}   ·   window: {dur}   ·   data from SkyCofl")

    def filtered(self) -> list[Investment]:
        text = self.filter_text.text().strip().lower()
        stat = self.filter_status.currentText()
        out = []
        for i in self.store.investments:
            if text and text not in f"{i.name} {i.tag} {i.notes}".lower():
                continue
            if stat != "All" and status_of(i) != stat:
                continue
            out.append(i)
        return out

    def render_table(self):
        tax = self.store.tax
        t = self.table
        t.setSortingEnabled(False)
        rows = self.filtered()
        t.setRowCount(len(rows))
        for r, i in enumerate(rows):
            inv_total = total_cost(i)
            un, re_ = unrealized_pl(i, tax), realized_pl(i, tax)
            total_pl = re_ + (un or 0) if (i.sales or i.price is not None) else None
            roi = (total_pl / inv_total * 100) if (total_pl is not None and inv_total) else None
            st = status_of(i)
            cells = [
                (i.name, i.name.lower(), None, False),
                (f"{held_qty(i):g} / {i.qty:g}", held_qty(i), None, True),
                (fmt_coins(i.cost_per), i.cost_per, None, True),
                (fmt_coins(inv_total), inv_total, None, True),
                (fmt_coins(i.price), i.price, None, True),
                (fmt_coins(market_value(i)), market_value(i), None, True),
                (fmt_coins(un, True) if un is not None else "—", un, tone(un), True),
                (fmt_coins(re_, True) if i.sales else "—", re_ if i.sales else None, tone(re_) if i.sales else None, True),
                (fmt_coins(total_pl, True) if total_pl is not None else "—", total_pl, tone(total_pl), True),
                (fmt_pct(roi), roi, tone(roi), True),
                (fmt_coins(i.volume) if i.volume is not None else "—", i.volume, None, True),
                (st, st, None, False),
                (i.date or "—", i.date or "", None, False),
            ]
            for c, (txt, key, tn, right) in enumerate(cells):
                it = NumItem(txt, key)
                if right:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                else:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                color = {"pos": GREEN, "neg": RED}.get(tn)
                if c == 11:
                    color = {"Holding": ACCENT, "Partial": AMBER, "Sold": MUTED}[st]
                if color:
                    it.setForeground(QBrush(QColor(color)))
                if c == 0:
                    it.setData(Qt.ItemDataRole.UserRole + 1, i.id)
                    it.setToolTip(f"Tag: {i.tag}\n{i.notes}".strip())
                if c == 4 and i.updated:
                    it.setToolTip(f"Updated {i.updated}")
                t.setItem(r, c, it)
        t.setSortingEnabled(True)
        n = len(self.store.investments)
        self.inv_sub.setText(f"{len(rows)} shown · {n} total   ·   double-click a row to edit")

    # --------------------------------------------------------------- actions
    def current_inv(self) -> Investment | None:
        r = self.table.currentRow()
        if r < 0 or self.table.item(r, 0) is None:
            QMessageBox.information(self, APP_NAME, "Select an investment in the table first.")
            return None
        return self.store.find(self.table.item(r, 0).data(Qt.ItemDataRole.UserRole + 1))

    def add_investment(self):
        dlg = InvestmentDialog(self)
        if dlg.exec() and dlg.data:
            inv = Investment(id=uuid.uuid4().hex, **dlg.data)
            self.store.investments.append(inv)
            self.store.save()
            self.render_all()
            self.refresh_prices(only={inv.id})

    def edit_investment(self):
        inv = self.current_inv()
        if not inv:
            return
        dlg = InvestmentDialog(self, inv)
        if dlg.exec() and dlg.data:
            tag_changed = dlg.data["tag"] != inv.tag
            for k, v in dlg.data.items():
                setattr(inv, k, v)
            if tag_changed:
                inv.price = inv.volume = None
            self.store.save()
            self.render_all()
            if tag_changed:
                self.refresh_prices(only={inv.id})

    def record_sale(self):
        inv = self.current_inv()
        if not inv:
            return
        if held_qty(inv) <= 0:
            return QMessageBox.information(self, APP_NAME, "Everything from this investment is already sold.")
        dlg = SaleDialog(self, inv, self.store.tax)
        if dlg.exec() and dlg.data:
            inv.sales.append(dlg.data)
            self.store.save()
            self.render_all()

    def delete_investment(self):
        inv = self.current_inv()
        if not inv:
            return
        if QMessageBox.question(self, APP_NAME, f"Delete “{inv.name}” and its sales history?") == QMessageBox.StandardButton.Yes:
            self.store.investments.remove(inv)
            self.store.save()
            self.render_all()

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", "skyblock_investments.csv", "CSV (*.csv)")
        if not path:
            return
        tax = self.store.tax
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["item", "tag", "qty_bought", "qty_sold", "cost_each", "total_invested", "price_now",
                        "market_value_held", "unrealized_pl", "realized_pl", "bought", "notes"])
            for i in self.store.investments:
                w.writerow([i.name, i.tag, i.qty, sold_qty(i), i.cost_per, total_cost(i), i.price,
                            market_value(i), unrealized_pl(i, tax), realized_pl(i, tax), i.date, i.notes])
        self.set_status(f"Exported to {Path(path).name}")

    # --------------------------------------------------------------- refresh
    def refresh_prices(self, only: set | None = None):
        if self.worker and self.worker.isRunning():
            return
        invs = [i for i in self.store.investments
                if held_qty(i) > 0 and i.tag and (only is None or i.id in only)]
        if not invs:
            self.set_status("Nothing to refresh")
            return
        s = self.store.settings
        self.errors = []
        self.worker = RefreshWorker([(i.id, i.tag) for i in invs], s["duration"], s["value_mode"])
        self.worker.progress.connect(lambda i, n, tag: self.set_status(f"Fetching {i + 1}/{n}\n{tag}"))
        self.worker.result.connect(self.on_price)
        self.worker.error.connect(self.on_price_error)
        self.worker.done.connect(self.on_refresh_done)
        self.set_busy(True)
        self.worker.start()

    def on_price(self, iid, price, volume):
        inv = self.store.find(iid)
        if inv:
            inv.price, inv.volume = price, volume
            inv.updated = datetime.now().strftime("%Y-%m-%d %H:%M")

    def on_price_error(self, iid, msg):
        inv = self.store.find(iid)
        self.errors.append((inv.name if inv else iid, msg))

    def on_refresh_done(self):
        self.set_busy(False)
        now = datetime.now()
        self.store.settings["last_refresh"] = now.isoformat(timespec="seconds")
        self.snapshot(now)
        self.store.save()
        self.render_all()
        if self.errors:
            self.set_status(f"Updated {now:%H:%M} — {len(self.errors)} failed")
            lines = "\n".join(f"• {n}: {m}" for n, m in self.errors[:12])
            QMessageBox.warning(self, APP_NAME,
                                f"Some prices couldn't be fetched:\n\n{lines}\n\n"
                                "If an item isn't found, edit it and pick it from the search list "
                                "so the Coflnet tag is correct (runes/skins can have unusual tags).")
        else:
            self.set_status(f"Prices updated {now:%H:%M}")

    def snapshot(self, now: datetime):
        priced = [i for i in self.store.investments if i.price is not None and held_qty(i) > 0]
        if not priced:
            return
        snap = {"t": now.isoformat(timespec="seconds"),
                "value": sum(market_value(i) for i in priced),
                "cost": sum(held_qty(i) * i.cost_per for i in priced)}
        h = self.store.history
        if h and (now - datetime.fromisoformat(h[-1]["t"])).total_seconds() < 600:
            h[-1] = snap  # don't spam points when refreshing repeatedly
        else:
            h.append(snap)

    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(3000)
        self.store.save()
        super().closeEvent(e)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(QSS)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
