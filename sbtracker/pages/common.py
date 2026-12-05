"""Pieces shared by several pages: API key panel, board cards, page scaffolding."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QInputDialog, QLineEdit, QMenu, QMessageBox, QScrollArea,
                               QVBoxLayout, QWidget)

from .. import hypixel, theme
from ..net import RateLimited
from ..models import BOARD_COLORS, Board, summarize_board
from ..util import fmt_coins, fmt_pct, tone
from ..widgets import ApiUsageMeter, button, color_dot, label, run_task

APP = "Skyblock Investment Tracker"


def scroll_page(max_width: int | None = None):
    """-> (outer page widget, inner content layout). Content is centered with an optional max width."""
    page = QWidget()
    page.setObjectName("page")
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setFrameShape(QFrame.Shape.NoFrame)
    outer.addWidget(sc)
    inner = QWidget()
    inner.setObjectName("pageInner")
    sc.setWidget(inner)
    h = QHBoxLayout(inner)
    h.setContentsMargins(32, 28, 32, 32)
    col = QWidget()
    if max_width:
        col.setMaximumWidth(max_width)
    v = QVBoxLayout(col)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(16)
    h.addStretch(1)
    h.addWidget(col, 100)
    h.addStretch(1)
    return page, v


class ApiKeyPanel(QFrame):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setObjectName("panel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)
        head = QHBoxLayout()
        ic = label()
        ic.setPixmap(theme.icon_pixmap("key", theme.GOLD, 20))
        head.addWidget(ic)
        head.addWidget(label("Hypixel API key", "h3"))
        head.addStretch(1)
        self.state = label("", "badge")
        head.addWidget(self.state)
        lay.addLayout(head)
        lay.addWidget(label("Only needed to import items from a player's storage. Get a personal key at "
                            "developer.hypixel.net — it stays on this computer.", "muted", wrap=True))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.edit = QLineEdit(ctx.key)
        self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit.setPlaceholderText("Paste your key — xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx")
        self.eye = self.edit.addAction(theme.icon("eye", theme.MUTED), QLineEdit.ActionPosition.TrailingPosition)
        self.eye.setToolTip("Show or hide the key")
        self.eye.triggered.connect(self.toggle_visible)
        row.addWidget(self.edit, 1)
        self.save_btn = button("Save", slot=self.save)
        self.test_btn = button("Test key", tip="Uses 1 request", slot=self.test)
        row.addWidget(self.save_btn)
        row.addWidget(self.test_btn)
        lay.addLayout(row)
        self.msg = label("", "small", wrap=True)
        self.msg.hide()
        lay.addWidget(self.msg)
        lay.addWidget(ApiUsageMeter(ctx.budget))
        self.edit.textChanged.connect(lambda *_: self.refresh_state())
        self.refresh_state()

    def say(self, text: str, color: str | None = None):
        self.msg.setStyleSheet(f"color: {color};" if color else "")
        self.msg.setText(text)
        self.msg.setVisible(bool(text))

    def reload(self):
        """Pick up a key saved elsewhere (e.g. in the new-board wizard)."""
        if not self.edit.hasFocus():
            self.edit.setText(self.ctx.key)
        self.refresh_state()

    def toggle_visible(self):
        pw = self.edit.echoMode() == QLineEdit.EchoMode.Password
        self.edit.setEchoMode(QLineEdit.EchoMode.Normal if pw else QLineEdit.EchoMode.Password)

    def refresh_state(self):
        saved = self.ctx.key
        typed = self.edit.text().strip()
        if not saved:
            self.state.setText("Not set")
        elif typed != saved:
            self.state.setText("Unsaved changes")
        else:
            self.state.setText("Saved")

    def save(self):
        k = self.edit.text().strip()
        self.ctx.store.settings["hypixel_key"] = k
        self.ctx.store.save()
        self.refresh_state()
        self.say("Key saved." if k else "Key removed.")

    def test(self):
        k = self.edit.text().strip()
        if not k:
            self.say("Paste a key first.")
            return
        self.test_btn.setEnabled(False)
        self.say("Testing… (uses 1 request)")
        run_task(hypixel.validate_key, k, self.ctx.budget, on_ok=lambda _: self.tested(True, None),
                 on_fail=lambda e: self.tested(False, e))

    def tested(self, ok: bool, err):
        self.test_btn.setEnabled(True)
        if ok:
            if self.edit.text().strip() != self.ctx.key:
                self.save()
            self.say("The key works and is saved.", theme.GREEN)
        else:
            self.say(str(err), theme.AMBER if isinstance(err, RateLimited) else theme.RED)


class BoardCard(QFrame):
    """Clickable summary of a board (used on the start screen)."""
    opened = Signal(object)
    starred = Signal(object)

    def __init__(self, board: Board, tax: float):
        super().__init__()
        self.board = board
        self.setObjectName("boardCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(132)
        s = summarize_board(board, tax)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 12, 16)
        lay.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(color_dot(board.color, 10))
        name = label(board.name, "h3")
        top.addWidget(name, 1)
        star = button("", "star", "star", icon_color=theme.GOLD if board.favorite else theme.FAINT,
                      tip="Remove from favorites" if board.favorite else "Add to favorites")
        star.setIcon(theme.icon("star", theme.GOLD if board.favorite else theme.FAINT, 18, filled=board.favorite))
        star.clicked.connect(lambda: self.starred.emit(self.board))
        top.addWidget(star)
        lay.addLayout(top)
        lay.addWidget(label(board.subtitle, "small"))
        lay.addStretch(1)
        lay.addWidget(label(fmt_coins(s["value"]) if s["value"] else "—", "statValue"))
        pl = QHBoxLayout()
        txt = (f"{fmt_coins(s['total'], True)} ({fmt_pct(s['roi'])})" if s["invested"] and s["roi"] is not None
               else "No prices yet" if s["n"] else "Empty board")
        pl_lbl = label(txt)
        pl_lbl.setStyleSheet(f"color: {theme.tone_color(tone(s['total'])) if s['invested'] else theme.MUTED};")
        pl.addWidget(pl_lbl)
        pl.addStretch(1)
        pl.addWidget(label(f"{s['n']} item{'s' if s['n'] != 1 else ''}", "faint"))
        lay.addLayout(pl)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.opened.emit(self.board)


def board_actions_menu(parent, ctx, board: Board, on_changed, on_deleted) -> QMenu:
    m = QMenu(parent)
    m.addAction(theme.icon("edit", theme.MUTED), "Rename…", lambda: rename_board(parent, ctx, board, on_changed))
    colors = m.addMenu("Color")
    for c in BOARD_COLORS:
        def pick(c=c):
            board.color = c
            ctx.store.save()
            on_changed()
        colors.addAction(_color_icon(c), "", pick)
    m.addAction(theme.icon("star", theme.GOLD, filled=board.favorite),
                "Remove from favorites" if board.favorite else "Add to favorites",
                lambda: (setattr(board, "favorite", not board.favorite), ctx.store.save(), on_changed()))
    m.addSeparator()
    m.addAction(theme.icon("trash", theme.RED), "Delete board…", lambda: delete_board(parent, ctx, board, on_deleted))
    return m


def _color_icon(c):
    from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
    px = QPixmap(28, 28)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(c))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(4, 4, 20, 20)
    p.end()
    return QIcon(px)


def rename_board(parent, ctx, board: Board, on_changed):
    name, ok = QInputDialog.getText(parent, "Rename board", "Board name:", text=board.name)
    if ok and name.strip():
        board.name = name.strip()
        ctx.store.save()
        on_changed()


def delete_board(parent, ctx, board: Board, on_deleted):
    n = len(board.investments)
    ans = QMessageBox.question(parent, APP, f"Delete “{board.name}” and its {n} investment{'s' if n != 1 else ''}? "
                                            "This can't be undone.")
    if ans == QMessageBox.StandardButton.Yes:
        ctx.store.delete_board(board)
        ctx.toast(f"Deleted “{board.name}”.", "info")
        on_deleted()
