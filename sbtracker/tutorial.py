"""First-launch guided tour: dims the window, spotlights one control at a time, uses a demo board."""
from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from . import theme
from .models import Board, Investment, new_id
from .widgets import button, label


def demo_board() -> Board:
    """Sample data for the tour (never saved)."""
    b = Board(id="demo", name="Demo board", kind="player", color=theme.GOLD, player_name="Steve",
              profile_name="Mango", favorite=True, last_refresh=datetime.now().isoformat(timespec="seconds"))
    rows = [
        ("Hyperion", "HYPERION", 1, 905e6, 968e6, 31, "LEGENDARY", []),
        ("Paladin Mineral Helmet Skin", "PALADIN_MINERAL_HELMET_SKIN", 6, 38e6, 51.5e6, 4, "EPIC",
         [{"qty": 2, "price": 55e6, "date": "2026-11-20"}]),
        ("Wither Catalyst", "WITHER_CATALYST", 64, 1.9e6, 1.62e6, 220, "RARE", []),
        ("Ender Dragon Pet", "PET_ENDER_DRAGON", 1, 610e6, 655e6, 6, "LEGENDARY", []),
        ("Fading Rainbow Rune III", "UNIQUE_RUNE_RAINBOW", 3, 21e6, 17.8e6, 9, "MYTHIC", []),
        ("Necron's Handle", "NECRON_HANDLE", 1, None, 498e6, 12, "EPIC", []),
    ]
    for name, tag, qty, cost, price, vol, rarity, sales in rows:
        b.investments.append(Investment(id=new_id(), name=name, tag=tag, qty=qty, cost_per=cost, price=price,
                                        volume=vol, rarity=rarity, sales=sales, date="2026-11-12",
                                        source="Ender Chest"))
    base = datetime.now() - timedelta(days=12)
    value = 1.86e9
    for d in range(13):
        value *= 1 + [0.004, -0.006, 0.011, 0.003, -0.002, 0.008, 0.006, -0.004, 0.009, 0.002, 0.005, 0.007, 0.001][d]
        b.history.append({"t": (base + timedelta(days=d)).isoformat(timespec="seconds"),
                          "value": value, "cost": 1.81e9})
    return b


class TutorialOverlay(QWidget):
    finished = Signal()

    def __init__(self, host: QWidget, steps: list[dict]):
        super().__init__(host)
        self.steps = steps
        self.i = 0
        self.hole: QRect | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.bubble = QFrame(self)
        self.bubble.setStyleSheet(f"QFrame#bubble {{ background: {theme.PANEL}; border: 1px solid {theme.GOLD};"
                                  f" border-radius: 14px; }}")
        self.bubble.setObjectName("bubble")
        bl = QVBoxLayout(self.bubble)
        bl.setContentsMargins(20, 16, 20, 14)
        bl.setSpacing(8)
        self.count = label("", "small")
        self.title = label("", "h3")
        self.body = label("", "muted", wrap=True)
        self.body.setTextFormat(Qt.TextFormat.RichText)
        bl.addWidget(self.count)
        bl.addWidget(self.title)
        bl.addWidget(self.body)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.skip_btn = button("Skip tour", kind="ghost", slot=self.finish)
        self.back_btn = button("Back", kind="ghost", slot=self.back)
        self.next_btn = button("Next", kind="primary", slot=self.next)
        row.addWidget(self.skip_btn)
        row.addStretch(1)
        row.addWidget(self.back_btn)
        row.addWidget(self.next_btn)
        bl.addLayout(row)
        self.bubble.setFixedWidth(390)

        host.installEventFilter(self)
        self.setGeometry(host.rect())
        self.show()
        self.raise_()
        self.setFocus()
        self.go(0)

    # -------------------------------------------------------------- control
    def go(self, i: int):
        self.i = max(0, min(i, len(self.steps) - 1))
        step = self.steps[self.i]
        if step.get("prepare"):
            step["prepare"]()
        self.count.setText(f"{self.i + 1} of {len(self.steps)}")
        self.title.setText(step["title"])
        self.body.setText(step["body"])
        self.back_btn.setVisible(self.i > 0)
        last = self.i == len(self.steps) - 1
        self.next_btn.setText("Finish" if last else "Next")
        self.skip_btn.setVisible(not last)
        self.raise_()
        QTimer.singleShot(30, self.relayout)

    def next(self):
        if self.i >= len(self.steps) - 1:
            self.finish()
        else:
            self.go(self.i + 1)

    def back(self):
        self.go(self.i - 1)

    def finish(self):
        self.parent().removeEventFilter(self)
        self.hide()
        self.finished.emit()
        self.deleteLater()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Escape:
            self.finish()
        elif k in (Qt.Key.Key_Right, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.next()
        elif k == Qt.Key.Key_Left:
            self.back()

    def eventFilter(self, obj, ev):
        if obj is self.parent() and ev.type() == ev.Type.Resize:
            self.setGeometry(self.parent().rect())
            QTimer.singleShot(0, self.relayout)
        return False

    # -------------------------------------------------------------- layout
    def target_rect(self) -> QRect | None:
        fn = self.steps[self.i].get("target")
        if not fn:
            return None
        targets = fn()
        if targets is None:
            return None
        if not isinstance(targets, (list, tuple)):
            targets = [targets]
        rect = QRect()
        for w in targets:
            if w is None or not w.isVisible():
                continue
            top_left = w.mapTo(self.parent(), QPoint(0, 0))
            rect = rect.united(QRect(top_left, w.size()))
        return rect.adjusted(-8, -8, 8, 8) if not rect.isNull() else None

    def relayout(self):
        self.hole = self.target_rect()
        self.bubble.adjustSize()
        bw, bh = self.bubble.width(), self.bubble.sizeHint().height()
        W, H, m = self.width(), self.height(), 16
        if self.hole is None:
            x, y = (W - bw) // 2, (H - bh) // 2
        else:
            h = self.hole
            if h.bottom() + m + bh < H:
                x, y = h.left(), h.bottom() + m
            elif h.top() - m - bh > 0:
                x, y = h.left(), h.top() - m - bh
            elif h.right() + m + bw < W:
                x, y = h.right() + m, h.top()
            elif h.left() - m - bw > 0:
                x, y = h.left() - m - bw, h.top()
            else:  # target fills the window: float the bubble inside it
                x, y = W - bw - 28, H - bh - 28
            x = max(m, min(x, W - bw - m))
            y = max(m, min(y, H - bh - m))
        self.bubble.setGeometry(x, y, bw, bh)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRect(QRectF(self.rect()))
        if self.hole is not None:
            hole = QPainterPath()
            hole.addRoundedRect(QRectF(self.hole), 14, 14)
            path = path.subtracted(hole)
        p.fillPath(path, QColor(6, 5, 14, 200))
        if self.hole is not None:
            p.setPen(QPen(QColor(theme.GOLD), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.hole), 14, 14)

    def mousePressEvent(self, e):
        e.accept()  # the app underneath is not clickable during the tour
