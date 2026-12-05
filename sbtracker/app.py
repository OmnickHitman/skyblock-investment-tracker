"""Main window: page navigation, wizards, toasts and the tutorial."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMainWindow, QStackedWidget, QWidget, QVBoxLayout

from . import theme, tutorial
from .context import AppContext
from .importer import ImportDialog
from .pages.board import BoardPage
from .pages.howto import HowToPage
from .pages.boards import BoardsPage
from .pages.settings import SettingsPage
from .pages.start import StartPage
from .widgets import ToastManager, run_task
from .wizard import BoardWizard

APP_NAME = "Skyblock Investment Tracker"
START, BOARDS, BOARD, SETTINGS, HOWTO = range(5)


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext | None = None):
        super().__init__()
        self.ctx = ctx or AppContext()
        self.setWindowTitle(APP_NAME)
        self.resize(1360, 880)
        self.setMinimumSize(1080, 700)
        self.setWindowIcon(app_icon())

        host = QWidget()
        host.setObjectName("page")
        self.setCentralWidget(host)
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack)
        self.ctx.toasts = ToastManager(host)

        self.start = StartPage(self.ctx)
        self.boards = BoardsPage(self.ctx)
        self.board_page = BoardPage(self.ctx)
        self.settings = SettingsPage(self.ctx)
        self.howto = HowToPage(self.ctx)
        for w in (self.start, self.boards, self.board_page, self.settings, self.howto):
            self.stack.addWidget(w)
        self.prev_page = START

        self.start.open_board.connect(self.open_board)
        self.start.new_board.connect(self.new_board)
        self.start.all_boards.connect(self.show_boards)
        self.start.settings.connect(self.show_settings)
        self.start.tutorial.connect(self.start_tutorial)
        self.start.howto.connect(self.show_howto)
        self.start.import_board.connect(self.import_board)
        self.howto.back.connect(self.close_howto)
        self.howto.import_board.connect(self.import_board)
        self.board_page.show_howto.connect(self.show_howto)
        self.boards.open_board.connect(self.open_board)
        self.boards.new_board.connect(self.new_board)
        self.boards.home.connect(self.show_start)
        self.board_page.home.connect(self.show_start)
        self.board_page.add_from_player.connect(self.import_into)
        self.settings.back.connect(self.close_settings)
        self.settings.tutorial.connect(self.start_tutorial)
        self.settings.changed.connect(self.board_page.setup_timer)

        self.show_start()
        if self.ctx.catalog.stale:
            run_task(self.ctx.catalog.refresh)
        if not self.ctx.store.settings.get("tutorial_done"):
            QTimer.singleShot(500, self.start_tutorial)

    # ------------------------------------------------------------ navigation
    def show_start(self):
        self.start.refresh()
        self.stack.setCurrentIndex(START)

    def show_boards(self):
        self.boards.refresh()
        self.stack.setCurrentIndex(BOARDS)

    def open_board(self, b):
        self.board_page.load(b)
        self.stack.setCurrentIndex(BOARD)

    def show_settings(self):
        self.prev_page = self.stack.currentIndex()
        self.settings.reload()
        self.stack.setCurrentIndex(SETTINGS)

    def close_settings(self):
        page = self.prev_page if self.prev_page != SETTINGS else START
        if page == BOARD and self.board_page.board:
            self.board_page.render_all()
        elif page == BOARDS:
            self.boards.refresh()
        else:
            self.start.refresh()
            page = START if page != BOARD else page
        self.stack.setCurrentIndex(page)

    def show_howto(self):
        if self.stack.currentIndex() != HOWTO:
            self.howto_prev = self.stack.currentIndex()
        self.stack.setCurrentIndex(HOWTO)

    def close_howto(self):
        page = getattr(self, "howto_prev", START)
        if page == START:
            self.show_start()
        elif page == BOARDS:
            self.show_boards()
        else:
            self.stack.setCurrentIndex(page)

    def import_board(self):
        dlg = ImportDialog(self, self.ctx)
        dlg.show_help.connect(lambda: (dlg.reject(), self.show_howto()))
        if dlg.exec() and dlg.result_board:
            self.ctx.toast(f"Imported “{dlg.result_board.name}” with {len(dlg.added)} investment(s).", "success")
            self.open_board(dlg.result_board)

    def new_board(self):
        dlg = BoardWizard(self, self.ctx)
        if dlg.exec() and dlg.result_board:
            self.ctx.toast(f"Created “{dlg.result_board.name}”.", "success")
            self.open_board(dlg.result_board)
            if dlg.added:
                self.board_page.refresh_prices(quiet=True)

    def import_into(self, board):
        dlg = BoardWizard(self, self.ctx, board)
        if dlg.exec() and dlg.added:
            self.board_page.render_all()
            self.board_page.refresh_prices(only={i.id for i in dlg.added}, quiet=True)
            self.ctx.toast(f"Added {len(dlg.added)} investment(s) to “{board.name}”.", "success")

    # ------------------------------------------------------------ tutorial
    def start_tutorial(self):
        if getattr(self, "tour", None):
            return
        real_page = self.stack.currentIndex()
        demo = tutorial.demo_board()
        bp, sp = self.board_page, self.start

        def on_start():
            sp.refresh()
            self.stack.setCurrentIndex(START)

        def on_board(tab=0):
            def f():
                if bp.board is not demo:
                    bp.load(demo, demo=True)
                bp.tabs.set_index(tab)
                bp.stack.setCurrentIndex(tab)
                self.stack.setCurrentIndex(BOARD)
            return f

        steps = [
            dict(prepare=on_start, title="Welcome!",
                 body="This tracker keeps your Skyblock investments in one place: what you paid, what "
                      "it's worth today, and what you've made. This tour takes about a minute. "
                      "You can skip it now and replay it later."),
            dict(prepare=on_start, target=lambda: sp.new_btn, title="Boards are your portfolios",
                 body="Create a board for each profile, alt account or strategy. Start it <b>blank</b>, or "
                      "<b>from a player</b> to pick items out of their inventory, ender chest, backpacks "
                      "and personal vault."),
            dict(prepare=on_start, target=lambda: sp.fav_box, title="Favorites",
                 body="Star a board to pin it here with its current value and profit. "
                      "Click a card to open the board."),
            dict(prepare=on_start, target=lambda: sp.all_btn, title="All boards",
                 body="See every board with its value, profit and return. Search, sort, rename, recolor "
                      "or delete boards from there."),
            dict(prepare=on_start, target=lambda: sp.sheet_box, title="Bring your existing sheet",
                 body="Already tracking in Excel or Google Sheets? <b>How to import your sheets</b> shows the exact "
                      "format and gives you instructions to paste into ChatGPT or Gemini along with your sheet. "
                      "Then import the result as a new board."),
            dict(prepare=on_start, target=lambda: sp.key_panel, title="Your Hypixel API key",
                 body="Only needed to import from a player's storage. The app never uses more than "
                      "<b>50 requests a minute</b>; if it gets there, requests pause until the next minute. "
                      "The bar shows how much of this minute's allowance is used."),
            dict(prepare=on_board(0), target=lambda: bp.title, title="Inside a board",
                 body="This is a demo board with sample items, so you can see everything filled in. "
                      "Nothing here is saved."),
            dict(prepare=on_board(0), target=lambda: list(bp.cards.values()), title="Your numbers at a glance",
                 body="<b>Board value</b> is what your held items are worth now. <b>Unrealized</b> is profit on "
                      "items you still hold, <b>Realized</b> is profit from sales, and <b>Return</b> is total "
                      "profit compared with what you invested."),
            dict(prepare=on_board(0), target=lambda: [bp.pl_view, bp.alloc_view], title="Charts",
                 body="See which items are winning or losing, and where your coins are sitting. "
                      "Below them, a value-over-time chart adds a point every time prices refresh."),
            dict(prepare=on_board(0), target=lambda: bp.refresh_btn, title="Refresh prices",
                 body="Prices come from SkyCofl's sales history. Choose the time window and how prices are "
                      "worked out (average, median or latest) in Settings."),
            dict(prepare=on_board(0), target=lambda: bp.add_btn, title="Add investments",
                 body="Add an item <b>manually</b> by searching the full Skyblock item list, entering either "
                      "the cost per item or the total you paid. Pick coins, k, M or B next to the amount so "
                      "12.5 means what you think. You can also add <b>from a player's storage</b> or "
                      "<b>import a sheet</b>."),
            dict(prepare=on_board(1), target=lambda: bp.table, title="The investments table",
                 body="Every purchase with its cost, current price, profit and daily sales volume. Click a column "
                      "header to sort. Double-click a <b>cost</b> or <b>date</b> to change it right in the table, "
                      "or double-click anywhere else to open the full editor. Right-click for more, and select "
                      f"several rows to delete them together. <span style='color:{theme.AMBER}'>Add cost</span> "
                      "marks items without a cost; a ⚠ marks costs that look like a missing M."),
            dict(prepare=on_board(1), target=lambda: [bp.sale_btn, bp.edit_btn, bp.del_btn],
                 title="Record sales",
                 body="Select a row, then <b>Record sale</b> when you sell some or all of it. Partial sales "
                      "are fine; the profit moves from unrealized to realized."),
            dict(prepare=on_board(1), target=lambda: bp.export_btn, title="Export",
                 body="Save a board as an import-ready CSV (a backup you can import again), an Excel workbook, "
                      "or a text summary to share."),
            dict(prepare=on_board(1), target=lambda: bp.more_btn, title="Board options",
                 body="Fix cost units in bulk, import into this board, rename it, change its color, favorite it, "
                      "or delete it."),
            dict(prepare=on_start, target=lambda: sp.help_btn, title="You're all set",
                 body="Replay this tour any time from <b>Tutorial</b> here or from Settings. "
                      "Start by creating your first board."),
        ]

        def done():
            self.tour = None
            self.ctx.store.settings["tutorial_done"] = True
            self.ctx.store.save()
            self.board_page.board = None
            self.show_start() if real_page != SETTINGS else self.stack.setCurrentIndex(SETTINGS)

        self.tour = tutorial.TutorialOverlay(self.centralWidget(), steps)
        self.tour.finished.connect(done)

    # ------------------------------------------------------------ events
    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.ctx.toasts:
            self.ctx.toasts.layout()

    def closeEvent(self, e):
        self.board_page.stop_worker()
        self.ctx.store.save()
        super().closeEvent(e)


def resource(rel: str) -> Path:
    """Path to a bundled file, both from source and inside the packaged .exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / rel


def app_icon() -> QIcon:
    p = resource("assets/icon.png")
    return QIcon(str(p)) if p.exists() else theme.icon("coins", theme.GOLD, 64)


def selftest() -> int:
    """Build every page off-screen; returns 0 when the app loads."""
    app = QApplication(sys.argv)
    ctx = AppContext()
    ctx.store.settings["tutorial_done"] = True
    app.setStyleSheet(theme.stylesheet(ctx.store.dir / "ui"))
    win = MainWindow(ctx)
    win.show()
    for page in (win.show_boards, win.show_settings, win.show_howto, win.show_start):
        page()
        app.processEvents()
    from . import io_formats
    assert io_formats.parse_text(io_formats.TEMPLATE_CSV).lots
    import openpyxl  # noqa: F401  (Excel export must be bundled)
    win.close()
    print("selftest ok")
    return 0


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setFont(theme.app_font())
    app.setWindowIcon(app_icon())
    ctx = AppContext()
    app.setStyleSheet(theme.stylesheet(ctx.store.dir / "ui"))
    win = MainWindow(ctx)
    win.show()
    sys.exit(app.exec())
