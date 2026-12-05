"""Reusable widgets: background tasks, stat cards, toasts, segmented control, API usage meter."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QPropertyAnimation, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
                               QProgressBar, QPushButton, QSizePolicy, QTableWidgetItem, QVBoxLayout, QWidget)

from . import theme
from .net import RateLimited
from .theme import icon
from .util import tone

# ---------------------------------------------------------------------------
# Background tasks
# ---------------------------------------------------------------------------
_TASKS: set = set()


class Task(QObject):
    """Runs fn in a daemon Python thread and reports back on the UI thread.

    Daemon threads can't block or crash app exit the way a still-running QThread can."""
    ok = Signal(object)
    fail = Signal(object)
    finished = Signal()

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            self.ok.emit(self.fn(*self.args, **self.kwargs))
        except Exception as e:  # delivered to the UI thread
            self.fail.emit(e)
        self.finished.emit()


def run_task(fn, *args, on_ok=None, on_fail=None, **kwargs) -> Task:
    t = Task(fn, *args, **kwargs)
    q = Qt.ConnectionType.QueuedConnection
    if on_ok:
        t.ok.connect(on_ok, q)
    if on_fail:
        t.fail.connect(on_fail, q)
    _TASKS.add(t)
    t.finished.connect(lambda: _TASKS.discard(t), q)
    t.start()
    return t


# ---------------------------------------------------------------------------
# Little builders
# ---------------------------------------------------------------------------
def label(text: str = "", name: str | None = None, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def button(text: str = "", icon_name: str | None = None, kind: str | None = None, tip: str = "",
           icon_color: str | None = None, slot=None) -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    if icon_name:
        color = icon_color or (theme.GOLD_INK if kind == "primary" else theme.TEXT if kind != "ghost" else theme.MUTED)
        b.setIcon(icon(icon_name, color, 18))
        b.setIconSize(QSize(16, 16))
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if slot:
        b.clicked.connect(slot)
    return b


def hline() -> QFrame:
    f = QFrame()
    f.setObjectName("hline")
    return f


def panel(name: str = "panel") -> QFrame:
    f = QFrame()
    f.setObjectName(name)
    return f


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


class StatCard(QFrame):
    def __init__(self, title: str):
        super().__init__()
        self.setObjectName("stat")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 13, 16, 13)
        lay.setSpacing(2)
        self.t = label(title, "statLabel")
        self.v = label("—", "statValue")
        self.s = label("", "statSub")
        for w in (self.t, self.v, self.s):
            lay.addWidget(w)

    def set(self, value: str, sub: str = "", t: str | None = None):
        self.v.setText(value)
        self.s.setText(sub)
        self.v.setStyleSheet(f"color: {theme.tone_color(t)};")


class NumItem(QTableWidgetItem):
    """Table cell that sorts by a key instead of its text (None sorts first)."""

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
        try:
            return a < b
        except TypeError:
            return str(a) < str(b)


class Segmented(QFrame):
    changed = Signal(int)

    def __init__(self, options: list[tuple[str, str | None]]):
        super().__init__()
        self.setObjectName("segBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.buttons = []
        for i, (text, ic) in enumerate(options):
            b = button(text, ic, "seg", icon_color=theme.MUTED)
            b.setCheckable(True)
            self.group.addButton(b, i)
            self.buttons.append(b)
            lay.addWidget(b)
        self.buttons[0].setChecked(True)
        self.group.idClicked.connect(self.changed.emit)

    def set_index(self, i: int):
        self.buttons[i].setChecked(True)

    def index(self) -> int:
        return self.group.checkedId()


# ---------------------------------------------------------------------------
# Toast notifications
# ---------------------------------------------------------------------------
class Toast(QFrame):
    COLORS = {"info": theme.BLUE, "success": theme.GREEN, "warn": theme.AMBER, "error": theme.RED}
    ICONS = {"info": "info", "success": "check", "warn": "alert", "error": "alert"}

    def __init__(self, parent, text: str, kind: str, action=None):
        super().__init__(parent)
        c = self.COLORS.get(kind, theme.BLUE)
        self.setStyleSheet(f"QFrame {{ background: {theme.RAISED}; border: 1px solid {theme.LINE};"
                           f" border-left: 3px solid {c}; border-radius: 10px; }}"
                           f" QLabel {{ border: none; background: transparent; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 14, 10)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(theme.icon_pixmap(self.ICONS.get(kind, "info"), c, 18))
        ic.setFixedWidth(20)
        lay.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
        lb = label(text, wrap=True)
        lb.setMinimumWidth(260)
        lb.setMaximumWidth(340)
        lay.addWidget(lb, 1)
        self.action_btn = None
        if action:
            self.action_btn = QPushButton(action[0])
            self.action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.action_btn.setStyleSheet(f"QPushButton {{ background: transparent; border: 1px solid {c};"
                                          f" border-radius: 7px; color: {c}; padding: 4px 10px; font-weight: 600; }}"
                                          f" QPushButton:hover {{ background: {theme.HOVER}; }}")
            lay.addWidget(self.action_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self.setMaximumWidth(460)
        self.eff = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.eff)
        self.anim = QPropertyAnimation(self.eff, b"opacity", self)


class ToastManager(QObject):
    def __init__(self, host: QWidget):
        super().__init__(host)
        self.host = host
        self.toasts: list[Toast] = []

    def show(self, text: str, kind: str = "info", ms: int = 4500, action=None):
        """action = (button text, callback) — e.g. ("Undo", restore)."""
        t = Toast(self.host, text, kind, action)
        if action:
            def run():
                self._dismiss(t)
                action[1]()
            t.action_btn.clicked.connect(run)
        t.adjustSize()
        t.show()
        t.raise_()
        self.toasts.append(t)
        t.anim.setDuration(160)
        t.anim.setStartValue(0.0)
        t.anim.setEndValue(1.0)
        t.anim.start()
        QTimer.singleShot(ms, lambda: self._dismiss(t))
        self.layout()

    def error(self, err):
        if isinstance(err, RateLimited):
            self.show(str(err), "warn", 7000)
        else:
            self.show(str(err), "error", 7000)

    def _dismiss(self, t: Toast):
        if t not in self.toasts:
            return
        t.anim.stop()
        t.anim.setDuration(220)
        t.anim.setStartValue(1.0)
        t.anim.setEndValue(0.0)
        t.anim.finished.connect(lambda: self._remove(t))
        t.anim.start()

    def _remove(self, t: Toast):
        if t in self.toasts:
            self.toasts.remove(t)
            t.deleteLater()
            self.layout()

    def layout(self):
        y = self.host.height() - 20
        for t in reversed(self.toasts):
            t.adjustSize()
            y -= t.height()
            t.move(self.host.width() - t.width() - 20, y)
            y -= 10


# ---------------------------------------------------------------------------
# Hypixel API usage meter (polls the limiter every second)
# ---------------------------------------------------------------------------
class ApiUsageMeter(QWidget):
    def __init__(self, budget, compact: bool = False):
        super().__init__()
        self.budget = budget
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)
        top = QHBoxLayout()
        self.text = label("", "small")
        self.text.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        top.addWidget(self.text)
        lay.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, budget.limit)
        lay.addWidget(self.bar)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self.tick()

    def tick(self):
        s = self.budget.status()
        self.bar.setValue(min(s["used"], s["limit"]))
        if s["blocked_for"]:
            self.text.setText(f"Paused for {s['blocked_for']}s — {s['reason'].lower()}")
            self._color(theme.RED)
        elif s["used"] >= s["limit"]:
            self.text.setText(f"{s['used']} of {s['limit']} requests used this minute · resets in {s['reset_in']}s")
            self._color(theme.RED)
        else:
            extra = ""
            if s["server_remaining"] is not None and s["server_limit"]:
                extra = f" · Hypixel reports {s['server_remaining']}/{s['server_limit']} left on the key"
            self.text.setText(f"{s['used']} of {s['limit']} requests used this minute{extra}")
            self._color(theme.AMBER if s["used"] >= s["limit"] * 0.8 else theme.GOLD)

    def _color(self, c):
        self.bar.setStyleSheet(f"QProgressBar::chunk {{ background: {c}; border-radius: 3px; }}")


def color_dot(color: str, size: int = 10) -> QLabel:
    d = QLabel()
    d.setFixedSize(size, size)
    d.setStyleSheet(f"background: {color}; border-radius: {size // 2}px;")
    return d


def tone_label(text: str, value) -> QLabel:
    lb = QLabel(text)
    lb.setStyleSheet(f"color: {theme.tone_color(tone(value))};")
    return lb
