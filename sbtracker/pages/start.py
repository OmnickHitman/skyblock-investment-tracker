"""Start screen: favorites, create / browse boards, Hypixel key."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from .. import theme
from ..widgets import button, clear_layout, label
from .common import ApiKeyPanel, BoardCard, scroll_page


class StartPage(QWidget):
    open_board = Signal(object)
    new_board = Signal()
    all_boards = Signal()
    settings = Signal()
    tutorial = Signal()
    howto = Signal()
    import_board = Signal()

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        page, v = scroll_page(980)
        lay.addWidget(page)

        corner = QHBoxLayout()
        corner.addStretch(1)
        self.help_btn = button("Tutorial", "help", "ghost", slot=self.tutorial.emit)
        self.settings_btn = button("Settings", "settings", "ghost", slot=self.settings.emit)
        corner.addWidget(self.help_btn)
        corner.addWidget(self.settings_btn)
        v.addLayout(corner)

        hero = QHBoxLayout()
        hero.setSpacing(18)
        coin = label()
        coin.setPixmap(theme.icon_pixmap("coins", theme.GOLD, 52))
        coin.setFixedSize(60, 60)
        hero.addWidget(coin, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addWidget(label("Skyblock Investment Tracker", "h1"))
        col.addWidget(label("Track what you bought, what it's worth now, and what you made.", "muted"))
        hero.addLayout(col, 1)
        v.addLayout(hero)
        v.addSpacing(10)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.new_btn = button("New board", "plus", "primary", slot=self.new_board.emit)
        self.new_btn.setMinimumHeight(42)
        self.all_btn = button("All boards", "grid", slot=self.all_boards.emit)
        self.all_btn.setMinimumHeight(42)
        actions.addWidget(self.new_btn)
        actions.addWidget(self.all_btn)
        actions.addStretch(1)
        v.addLayout(actions)
        v.addSpacing(6)

        self.fav_box = QFrame()
        self.fav_box.setObjectName("panel")
        fl = QVBoxLayout(self.fav_box)
        fl.setContentsMargins(20, 18, 20, 20)
        fl.setSpacing(12)
        head = QHBoxLayout()
        self.fav_title = label("Favorites", "h3")
        head.addWidget(self.fav_title)
        head.addStretch(1)
        self.fav_hint = label("", "small")
        head.addWidget(self.fav_hint)
        fl.addLayout(head)
        self.grid = QGridLayout()
        self.grid.setSpacing(12)
        fl.addLayout(self.grid)
        v.addWidget(self.fav_box)

        self.sheet_box = QFrame()
        self.sheet_box.setObjectName("panel")
        sb = QHBoxLayout(self.sheet_box)
        sb.setContentsMargins(20, 14, 16, 14)
        sb.setSpacing(12)
        ic = label()
        ic.setPixmap(theme.icon_pixmap("file", theme.GOLD, 20))
        sb.addWidget(ic)
        col2 = QVBoxLayout()
        col2.setSpacing(2)
        col2.addWidget(label("Bring your existing sheet", "h3"))
        col2.addWidget(label("Moving from Excel or Google Sheets? See the import format, or import a file now.",
                             "muted", wrap=True))
        sb.addLayout(col2, 1)
        self.howto_btn = button("How to import your sheets", "help", slot=self.howto.emit)
        sb.addWidget(self.howto_btn)
        sb.addWidget(button("Import a board", "download", slot=self.import_board.emit))
        v.addWidget(self.sheet_box)

        self.key_panel = ApiKeyPanel(ctx)
        v.addWidget(self.key_panel)
        v.addStretch(1)
        foot = label('Prices provided by <a style="color:#a19cc0" href="https://sky.coflnet.com/data">SkyCofl</a>. '
                     "Not affiliated with Hypixel.", "faint")
        foot.setOpenExternalLinks(True)
        v.addWidget(foot, 0, Qt.AlignmentFlag.AlignHCenter)

    def refresh(self):
        self.key_panel.reload()
        boards = self.ctx.store.boards
        favs = [b for b in boards if b.favorite]
        clear_layout(self.grid)
        self.all_btn.setText(f"All boards ({len(boards)})" if boards else "All boards")
        if favs:
            shown, title, hint = favs, "Favorites", ""
        else:
            shown = sorted(boards, key=lambda b: b.opened or b.created, reverse=True)[:3]
            title = "Recently opened" if shown else "Favorites"
            hint = "Star a board to pin it here." if shown else ""
        self.fav_title.setText(title)
        self.fav_hint.setText(hint)
        if not shown:
            empty = QVBoxLayout()
            empty.setSpacing(8)
            empty.addWidget(label("No boards yet", "h3"), 0, Qt.AlignmentFlag.AlignHCenter)
            empty.addWidget(label("A board is a portfolio: one profile, an alt, a flipping strategy — your call.",
                                  "muted"), 0, Qt.AlignmentFlag.AlignHCenter)
            b = button("Create your first board", "plus", "primary", slot=self.new_board.emit)
            empty.addWidget(b, 0, Qt.AlignmentFlag.AlignHCenter)
            w = QWidget()
            w.setLayout(empty)
            w.setMinimumHeight(150)
            self.grid.addWidget(w, 0, 0, 1, 3)
            return
        tax = self.ctx.store.tax
        for i, b in enumerate(shown[:9]):
            card = BoardCard(b, tax)
            card.opened.connect(self.open_board.emit)
            card.starred.connect(self.toggle_star)
            self.grid.addWidget(card, i // 3, i % 3)
        for c in range(3):
            self.grid.setColumnStretch(c, 1)

    def toggle_star(self, b):
        b.favorite = not b.favorite
        self.ctx.store.save()
        self.refresh()
