"""All boards: searchable, sortable list."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from .. import theme
from ..models import summarize_board
from ..util import fmt_coins, fmt_pct, tone
from ..widgets import button, clear_layout, color_dot, label
from .common import board_actions_menu, scroll_page

SORTS = ["Recently opened", "Name", "Value", "Profit"]


class BoardRow(QFrame):
    opened = Signal(object)

    def __init__(self, page, board, s: dict):
        super().__init__()
        self.board = board
        self.setObjectName("row")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 10, 12)
        lay.setSpacing(14)
        lay.addWidget(color_dot(board.color, 12))
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(label(board.name, "h3"))
        kind = "Player board" if board.kind == "player" else "Manual board"
        sub = board.subtitle if board.kind == "player" else kind
        col.addWidget(label(sub, "small"))
        lay.addLayout(col, 3)

        def stat(title, value, color=None):
            c = QVBoxLayout()
            c.setSpacing(1)
            c.addWidget(label(title, "statLabel"))
            v = label(value)
            v.setStyleSheet(f"font-weight: 600; color: {color or theme.TEXT};")
            c.addWidget(v)
            lay.addLayout(c, 1)

        stat("Items", str(s["n"]))
        stat("Value", fmt_coins(s["value"]) if s["value"] else "—")
        pl = f"{fmt_coins(s['total'], True)}" if s["invested"] else "—"
        stat("Profit", pl, theme.tone_color(tone(s["total"])) if s["invested"] else theme.MUTED)
        stat("ROI", fmt_pct(s["roi"]) if s["invested"] else "—",
             theme.tone_color(tone(s["roi"])) if s["invested"] else theme.MUTED)
        star = button("", None, "star", tip="Favorite")
        star.setIcon(theme.icon("star", theme.GOLD if board.favorite else theme.FAINT, 18, filled=board.favorite))
        star.clicked.connect(lambda: page.toggle_star(board))
        lay.addWidget(star)
        more = button("", "more", "star", tip="More")
        more.clicked.connect(lambda: board_actions_menu(self, page.ctx, board, page.refresh, page.refresh)
                             .exec(more.mapToGlobal(more.rect().bottomLeft())))
        lay.addWidget(more)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.opened.emit(self.board)


class BoardsPage(QWidget):
    open_board = Signal(object)
    new_board = Signal()
    home = Signal()

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        page, v = scroll_page(1080)
        lay.addWidget(page)
        top = QHBoxLayout()
        top.addWidget(button("Home", "back", "ghost", slot=self.home.emit))
        top.addStretch(1)
        v.addLayout(top)
        head = QHBoxLayout()
        head.addWidget(label("All boards", "h2"))
        head.addStretch(1)
        head.addWidget(button("New board", "plus", "primary", slot=self.new_board.emit))
        v.addLayout(head)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search boards, players or profiles…")
        self.search.addAction(theme.icon("search", theme.MUTED), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(lambda *_: self.refresh())
        self.sort = QComboBox()
        self.sort.addItems([f"Sort: {s}" for s in SORTS])
        self.sort.currentIndexChanged.connect(lambda *_: self.refresh())
        bar.addWidget(self.search, 1)
        bar.addWidget(self.sort)
        v.addLayout(bar)
        self.list = QVBoxLayout()
        self.list.setSpacing(8)
        v.addLayout(self.list)
        v.addStretch(1)

    def toggle_star(self, b):
        b.favorite = not b.favorite
        self.ctx.store.save()
        self.refresh()

    def refresh(self):
        clear_layout(self.list)
        tax = self.ctx.store.tax
        q = self.search.text().strip().lower()
        rows = []
        for b in self.ctx.store.boards:
            if q and q not in f"{b.name} {b.player_name} {b.profile_name}".lower():
                continue
            rows.append((b, summarize_board(b, tax)))
        mode = SORTS[self.sort.currentIndex()]
        if mode == "Name":
            rows.sort(key=lambda r: r[0].name.lower())
        elif mode == "Value":
            rows.sort(key=lambda r: -r[1]["value"])
        elif mode == "Profit":
            rows.sort(key=lambda r: -r[1]["total"])
        else:
            rows.sort(key=lambda r: r[0].opened or r[0].created, reverse=True)
        rows.sort(key=lambda r: not r[0].favorite)  # favorites first, stable
        if not rows:
            msg = "No boards match your search." if q else "No boards yet — create one to get started."
            self.list.addWidget(label(msg, "muted"), 0, Qt.AlignmentFlag.AlignHCenter)
            return
        for b, s in rows:
            r = BoardRow(self, b, s)
            r.opened.connect(self.open_board.emit)
            self.list.addWidget(r)
