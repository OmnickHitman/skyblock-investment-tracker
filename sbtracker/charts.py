"""Dashboard charts (Qt Charts)."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCharts import (QBarCategoryAxis, QBarSet, QChart, QChartView, QDateTimeAxis, QLineSeries,
                              QPieSeries, QStackedBarSeries, QValueAxis)
from PySide6.QtCore import QDateTime, QMargins, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen

from . import theme
from .util import pick_unit


def _base(title: str) -> QChart:
    ch = QChart()
    ch.setTitle(title)
    ch.setTitleBrush(QBrush(QColor(theme.TEXT)))
    f = QFont(theme.app_font())
    f.setPointSizeF(10.5)
    f.setWeight(QFont.Weight.DemiBold)
    ch.setTitleFont(f)
    ch.setBackgroundBrush(QBrush(QColor(theme.PANEL)))
    ch.setBackgroundPen(QPen(QColor(theme.LINE)))
    ch.setBackgroundRoundness(14)
    ch.setAnimationOptions(QChart.AnimationOption.NoAnimation)
    ch.legend().setLabelColor(QColor(theme.MUTED))
    ch.setMargins(QMargins(10, 8, 10, 8))
    return ch


def _axis(ax):
    ax.setLabelsColor(QColor(theme.MUTED))
    ax.setGridLineColor(QColor(theme.LINE))
    ax.setLinePenColor(QColor(theme.LINE))
    ax.setTitleBrush(QBrush(QColor(theme.FAINT)))
    f = QFont(theme.app_font())
    f.setPointSizeF(8.5)
    ax.setLabelsFont(f)


def pl_chart(items) -> QChart:
    ch = _base("Profit and loss by item")
    if not items:
        ch.setTitle("Profit and loss by item — add costs and refresh prices to see this")
        return ch
    if len(items) > 12:
        items = items[:6] + items[-6:]
    div, suf = pick_unit(max(abs(v) for _, v in items) or 1)
    pos, neg = QBarSet("Profit"), QBarSet("Loss")
    for s, c in ((pos, theme.GREEN), (neg, theme.RED)):
        s.setColor(QColor(c))
        s.setBorderColor(QColor(c))
    cats = []
    for name, v in items:
        cats.append(name if len(name) <= 16 else name[:15] + "…")
        pos.append(v / div if v > 0 else 0.0)
        neg.append(v / div if v < 0 else 0.0)
    series = QStackedBarSeries()
    series.setBarWidth(0.6)
    series.append(pos)
    series.append(neg)
    ch.addSeries(series)
    ax = QBarCategoryAxis()
    ax.append(cats)
    ax.setLabelsAngle(-30)
    _axis(ax)
    ax.setGridLineVisible(False)
    ch.addAxis(ax, Qt.AlignmentFlag.AlignBottom)
    series.attachAxis(ax)
    ay = QValueAxis()
    ay.setLabelFormat("%.1f")
    ay.setTitleText(f"coins ({suf})" if suf else "coins")
    _axis(ay)
    ch.addAxis(ay, Qt.AlignmentFlag.AlignLeft)
    series.attachAxis(ay)
    ay.applyNiceNumbers()
    ch.legend().setVisible(False)
    return ch


def alloc_chart(items) -> QChart:
    ch = _base("Where your coins are")
    items = [(n, v) for n, v in items if v > 0]
    if not items:
        ch.setTitle("Where your coins are — refresh prices to see this")
        return ch
    items.sort(key=lambda x: -x[1])
    if len(items) > 7:
        items = items[:7] + [("Everything else", sum(v for _, v in items[7:]))]
    total = sum(v for _, v in items)
    series = QPieSeries()
    series.setHoleSize(0.58)
    series.setPieSize(0.86)
    for i, (n, v) in enumerate(items):
        sl = series.append(f"{n if len(n) < 22 else n[:21] + '…'}   {v / total * 100:.0f}%", v)
        sl.setBrush(QBrush(QColor(theme.CHART_PALETTE[i % len(theme.CHART_PALETTE)])))
        sl.setBorderColor(QColor(theme.PANEL))
        sl.setBorderWidth(2)
    ch.addSeries(series)
    ch.legend().setAlignment(Qt.AlignmentFlag.AlignRight)
    f = QFont(theme.app_font())
    f.setPointSizeF(9)
    ch.legend().setFont(f)
    return ch


def history_chart(hist) -> QChart:
    ch = _base("Board value over time")
    pts = hist[-300:]
    if not pts:
        ch.setTitle("Board value over time — every price refresh adds a point")
        return ch
    div, suf = pick_unit(max(max(p["value"], p["cost"]) for p in pts) or 1)
    vs, cs = QLineSeries(), QLineSeries()
    vs.setName("Market value")
    cs.setName("What you paid (held items)")
    vs.setPen(QPen(QColor(theme.GOLD), 2.6))
    cs.setPen(QPen(QColor(theme.MUTED), 1.6, Qt.PenStyle.DashLine))
    vs.setPointsVisible(len(pts) < 40)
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
    ax.setFormat("d MMM")
    ax.setTickCount(6)
    lo, hi = min(xs), max(xs)
    if hi - lo < 3600_000:
        lo, hi = lo - 1800_000, hi + 1800_000
    if hi - lo < 3 * 86400_000:
        ax.setFormat("d MMM HH:mm")
    ax.setRange(QDateTime.fromMSecsSinceEpoch(int(lo)), QDateTime.fromMSecsSinceEpoch(int(hi)))
    _axis(ax)
    ay = QValueAxis()
    ymin, ymax = min(ys), max(ys)
    pad = (ymax - ymin) * 0.15 or max(ymax * 0.05, 1)
    ay.setRange(max(0.0, ymin - pad), ymax + pad)
    ay.setLabelFormat("%.1f")
    ay.setTitleText(f"coins ({suf})" if suf else "coins")
    _axis(ay)
    ch.addAxis(ax, Qt.AlignmentFlag.AlignBottom)
    ch.addAxis(ay, Qt.AlignmentFlag.AlignLeft)
    for s in (vs, cs):
        s.attachAxis(ax)
        s.attachAxis(ay)
    ay.applyNiceNumbers()
    ch.legend().setAlignment(Qt.AlignmentFlag.AlignTop)
    return ch


def chart_view(min_h: int) -> QChartView:
    v = QChartView()
    v.setRenderHint(QPainter.RenderHint.Antialiasing)
    v.setMinimumHeight(min_h)
    v.setStyleSheet("background: transparent; border: none;")
    return v
