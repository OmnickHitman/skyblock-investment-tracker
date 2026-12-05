"""New-board wizard (blank or from a player) and 'add from player storage'."""
from __future__ import annotations

from collections import OrderedDict
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout,
                               QHeaderView, QLineEdit, QMessageBox, QPushButton, QStackedWidget, QTableWidget,
                               QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator,
                               QVBoxLayout, QWidget)

from . import hypixel, theme
from .models import BOARD_COLORS, Board, Investment, new_id, now_iso
from .net import ApiError, RateLimited
from .util import UNIT_LABELS, fmt_qty, parse_coins
from .widgets import button, label, run_task

APP = "Skyblock Investment Tracker"
P_CHOOSE, P_BLANK, P_PLAYER, P_PROFILE, P_PICK, P_COST = range(6)


class ChoiceCard(QFrame):
    def __init__(self, icon_name: str, title: str, body: str, on_click):
        super().__init__()
        self.setObjectName("choice")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.on_click = on_click
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(8)
        ic = label()
        ic.setPixmap(theme.icon_pixmap(icon_name, theme.GOLD, 28))
        lay.addWidget(ic)
        lay.addWidget(label(title, "h3"))
        lay.addWidget(label(body, "muted", wrap=True))
        lay.addStretch(1)
        self.setMinimumHeight(170)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.on_click()


class ColorPicker(QWidget):
    def __init__(self, current: str):
        super().__init__()
        self.value = current
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.btns = []
        for c in BOARD_COLORS:
            b = QPushButton()
            b.setFixedSize(28, 28)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, c=c: self.set(c))
            b.setProperty("c", c)
            self.btns.append(b)
            lay.addWidget(b)
        lay.addStretch(1)
        self.set(current)

    def set(self, c):
        self.value = c
        for b in self.btns:
            bc = b.property("c")
            ring = theme.TEXT if bc == c else "transparent"
            b.setStyleSheet(f"QPushButton {{ background: {bc}; border: 2px solid {ring}; border-radius: 14px; }}")


class BoardWizard(QDialog):
    """mode='new' creates a board; mode='import' adds items to an existing board."""

    def __init__(self, parent, ctx, board: Board | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.board = board
        self.mode = "import" if board else "new"
        self.result_board: Board | None = None
        self.added: list[Investment] = []
        self.player = None
        self.profiles: list[hypixel.Profile] = []
        self.groups = []
        self.history = []
        self.busy = False
        self.setWindowTitle("New board" if self.mode == "new" else "Add from player storage")
        self.setMinimumSize(760, 600)

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 18)
        root.setSpacing(14)
        self.title = label("", "h2")
        self.subtitle = label("", "muted", wrap=True)
        root.addWidget(self.title)
        root.addWidget(self.subtitle)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        for build in (self.build_choose, self.build_blank, self.build_player, self.build_profile,
                      self.build_pick, self.build_cost):
            self.stack.addWidget(build())

        foot = QHBoxLayout()
        self.back_btn = button("Back", "back", "ghost", slot=self.go_back)
        self.status = label("", "small", wrap=True)
        foot.addWidget(self.back_btn)
        foot.addWidget(self.status, 1)
        foot.addWidget(button("Cancel", kind="ghost", slot=self.reject))
        self.next_btn = button("Next", "next", "primary", slot=self.go_next)
        self.next_btn.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        foot.addWidget(self.next_btn)
        root.addLayout(foot)

        if self.mode == "import":
            if board.player_uuid:
                self.player = hypixel.Player(board.player_uuid, board.player_name)
                self.show_page(P_PROFILE, remember=False)
                self.load_profiles(auto_pick=board.profile_id)
            else:
                self.show_page(P_PLAYER, remember=False)
        else:
            self.show_page(P_CHOOSE, remember=False)

    # ------------------------------------------------------------------ pages
    def build_choose(self):
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 10, 0, 0)
        lay.setSpacing(16)
        lay.addWidget(ChoiceCard("file", "Blank board",
                                 "Start empty and add investments yourself, one by one.",
                                 lambda: self.show_page(P_BLANK)), 1)
        lay.addWidget(ChoiceCard("user", "From a player",
                                 "Look up a player, pick a Skyblock profile, and choose items from their "
                                 "inventory, ender chest, backpacks and personal vault.",
                                 lambda: self.show_page(P_PLAYER)), 1)
        return w

    def build_blank(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(label("Board name", "h3"))
        self.blank_name = QLineEdit()
        self.blank_name.setObjectName("big")
        self.blank_name.setPlaceholderText("e.g. Skin flips, Long-term holds, Alt account")
        lay.addWidget(self.blank_name)
        lay.addSpacing(8)
        lay.addWidget(label("Color", "h3"))
        self.blank_color = ColorPicker(self.ctx.store.next_color())
        lay.addWidget(self.blank_color)
        lay.addStretch(1)
        return w

    def build_player(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(label("Minecraft username or UUID", "h3"))
        row = QHBoxLayout()
        self.player_edit = QLineEdit()
        self.player_edit.setObjectName("big")
        self.player_edit.setPlaceholderText("e.g. Omnick_Hitman")
        self.player_edit.returnPressed.connect(self.go_next)
        row.addWidget(self.player_edit, 1)
        lay.addLayout(row)
        self.key_box = QFrame()
        self.key_box.setObjectName("panel")
        kl = QVBoxLayout(self.key_box)
        kl.setContentsMargins(16, 14, 16, 14)
        kl.addWidget(label("This needs your Hypixel API key", "h3"))
        kl.addWidget(label("Paste your personal key from developer.hypixel.net. It's saved on this computer only.",
                           "muted", wrap=True))
        krow = QHBoxLayout()
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText("xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx")
        krow.addWidget(self.key_edit, 1)
        krow.addWidget(button("Save key", "key", slot=self.save_key))
        kl.addLayout(krow)
        lay.addWidget(self.key_box)
        lay.addWidget(label("Uses 1 Hypixel request to load the player's profiles. Mojang is used to look up "
                            "the username, which doesn't count against your key.", "small", wrap=True))
        lay.addStretch(1)
        return w

    def build_profile(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(10)
        self.profile_head = label("", "h3")
        lay.addWidget(self.profile_head)
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumHeight(40)
        self.profile_combo.currentIndexChanged.connect(lambda *_: self.on_profile_changed())
        lay.addWidget(self.profile_combo)
        self.profile_note = label("", "muted", wrap=True)
        lay.addWidget(self.profile_note)
        self.name_wrap = QWidget()
        nl = QVBoxLayout(self.name_wrap)
        nl.setContentsMargins(0, 10, 0, 0)
        nl.setSpacing(8)
        nl.addWidget(label("Board name", "h3"))
        self.player_board_name = QLineEdit()
        self.player_board_name.setObjectName("big")
        nl.addWidget(self.player_board_name)
        nl.addWidget(label("Color", "h3"))
        self.player_color = ColorPicker(self.ctx.store.next_color())
        nl.addWidget(self.player_color)
        lay.addWidget(self.name_wrap)
        self.name_wrap.setVisible(self.mode == "new")
        lay.addStretch(1)
        return w

    def build_pick(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        top = QHBoxLayout()
        self.pick_filter = QLineEdit()
        self.pick_filter.setPlaceholderText("Filter items…")
        self.pick_filter.addAction(theme.icon("search", theme.MUTED), QLineEdit.ActionPosition.LeadingPosition)
        self.pick_filter.textChanged.connect(self.filter_tree)
        top.addWidget(self.pick_filter, 1)
        top.addWidget(button("Select all", kind="ghost", slot=lambda: self.check_all(True)))
        top.addWidget(button("Clear", kind="ghost", slot=lambda: self.check_all(False)))
        lay.addLayout(top)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Item", "Qty", "Price tag"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        h = self.tree.header()
        h.setStretchLastSection(False)
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.itemChanged.connect(lambda *_: self.update_pick_count())
        lay.addWidget(self.tree, 1)
        self.pick_count = label("", "small")
        lay.addWidget(self.pick_count)
        return w

    def build_cost(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        top = QHBoxLayout()
        self.combine = QCheckBox("Combine identical items into one investment")
        self.combine.setChecked(True)
        self.combine.toggled.connect(lambda *_: self.fill_cost_table())
        top.addWidget(self.combine)
        top.addStretch(1)
        top.addWidget(label("Plain numbers are in", "muted"))
        self.cost_unit = QComboBox()
        for key, text in UNIT_LABELS:
            self.cost_unit.addItem(text, key)
        self.cost_unit.setCurrentIndex(max(0, self.cost_unit.findData(
            self.ctx.store.settings.get("plain_unit", "coins"))))
        self.cost_unit.setToolTip("How to read a plain number like 12.5. A suffix (12.5m) always wins.")
        self.cost_unit.currentIndexChanged.connect(self.unit_changed)
        top.addWidget(self.cost_unit)
        lay.addLayout(top)
        self.cost_tbl = QTableWidget(0, 5)
        self.cost_tbl.setHorizontalHeaderLabels(["Item", "Qty", "From", "Cost is…", "Amount"])
        self.cost_tbl.verticalHeader().setVisible(False)
        self.cost_tbl.verticalHeader().setDefaultSectionSize(44)
        self.cost_tbl.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.cost_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        h = self.cost_tbl.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2):
            h.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        for c, width in ((3, 120), (4, 170)):
            h.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
            self.cost_tbl.setColumnWidth(c, width)
        lay.addWidget(self.cost_tbl, 1)
        lay.addWidget(label("Enter what you paid, either per item or for the whole stack. Leave an amount blank "
                            "to fill it in later — that item's profit stays empty until you do. "
                            "Current prices are fetched from SkyCofl after you continue.", "small", wrap=True))
        return w

    # ------------------------------------------------------------ navigation
    def show_page(self, page: int, remember: bool = True):
        if remember:
            self.history.append(self.stack.currentIndex())
        self.stack.setCurrentIndex(page)
        new = self.mode == "new"
        titles = {
            P_CHOOSE: ("Create a board", "A board is one portfolio — a profile, an account, or any group of "
                                         "investments you want to track together."),
            P_BLANK: ("Blank board", "Name it now; you can rename it any time."),
            P_PLAYER: ("Find the player", "Whose storage should the items come from?"),
            P_PROFILE: ("Choose a Skyblock profile", ""),
            P_PICK: ("Choose the items to track", "Tick the items that are investments. Everything else stays out."),
            P_COST: ("What did you pay?", ""),
        }
        t, s = titles[page]
        self.title.setText(t)
        self.subtitle.setText(s)
        self.subtitle.setVisible(bool(s))
        self.back_btn.setVisible(bool(self.history))
        self.status.setText("")
        self.next_btn.setVisible(page != P_CHOOSE)
        last = page == P_COST or page == P_BLANK
        self.next_btn.setText(("Create board" if new else "Add to board") if last else "Next")
        self.next_btn.setIcon(theme.icon("check" if last else "next", theme.GOLD_INK, 18))
        if page == P_PLAYER:
            self.key_box.setVisible(not self.ctx.key)
            self.player_edit.setFocus()
        if page == P_BLANK:
            self.blank_name.setFocus()

    def go_back(self):
        if self.busy or not self.history:
            return
        self.stack.setCurrentIndex(self.history.pop())
        self.show_page(self.stack.currentIndex(), remember=False)

    def set_busy(self, busy: bool, text: str = ""):
        self.busy = busy
        self.next_btn.setEnabled(not busy)
        self.back_btn.setEnabled(not busy)
        self.status.setStyleSheet("")
        self.status.setText(text)

    def fail(self, err):
        self.set_busy(False)
        self.status.setStyleSheet(f"color: {theme.AMBER if isinstance(err, RateLimited) else theme.RED};")
        self.status.setText(str(err))
        if isinstance(err, RateLimited):
            self.ctx.toast_error(err)

    def go_next(self):
        if self.busy:
            return
        page = self.stack.currentIndex()
        if page == P_BLANK:
            name = self.blank_name.text().strip()
            if not name:
                self.status.setText("Give the board a name.")
                return
            b = Board(id=new_id(), name=name, kind="blank", color=self.blank_color.value, created=now_iso())
            self.ctx.store.add_board(b)
            self.result_board = b
            self.accept()
        elif page == P_PLAYER:
            self.find_player()
        elif page == P_PROFILE:
            self.open_profile()
        elif page == P_PICK:
            if not self.checked_items():
                self.status.setText("Tick at least one item.")
                return
            self.show_page(P_COST)
            self.fill_cost_table()
        elif page == P_COST:
            self.finish()

    # ------------------------------------------------------------ player/profile
    def save_key(self):
        k = self.key_edit.text().strip()
        if not k:
            return
        self.ctx.store.settings["hypixel_key"] = k
        self.ctx.store.save()
        self.key_box.hide()
        self.ctx.toast("Hypixel API key saved.", "success")

    def find_player(self):
        text = self.player_edit.text().strip()
        if not text:
            self.status.setText("Type a username or UUID.")
            return
        if not self.ctx.key:
            self.key_box.show()
            self.status.setText("Add your Hypixel API key first.")
            return
        self.set_busy(True, "Looking up the player…")

        def work():
            p = hypixel.resolve_player(text)
            return p, hypixel.get_profiles(p, self.ctx.key, self.ctx.budget)

        run_task(work, on_ok=self.on_profiles, on_fail=self.fail)

    def load_profiles(self, auto_pick: str = ""):
        self.set_busy(True, f"Loading {self.player.name}'s profiles…")
        self.auto_pick = auto_pick
        run_task(hypixel.get_profiles, self.player, self.ctx.key, self.ctx.budget,
                 on_ok=lambda profs: self.on_profiles((self.player, profs)), on_fail=self.fail)

    def on_profiles(self, result):
        player, profiles = result
        self.set_busy(False)
        self.player = player
        if not profiles:
            self.fail(ApiError(f"{player.name} has no Skyblock profiles."))
            return
        self.profiles = profiles
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for p in profiles:
            self.profile_combo.addItem(p.label, p.id)
        self.profile_combo.blockSignals(False)
        pick = getattr(self, "auto_pick", "")
        idx = self.profile_combo.findData(pick) if pick else -1
        self.profile_combo.setCurrentIndex(max(idx, 0))
        self.profile_head.setText(f"{player.name}'s profiles")
        if self.stack.currentIndex() != P_PROFILE:
            self.show_page(P_PROFILE)
        self.on_profile_changed()
        if idx >= 0 and self.mode == "import":
            self.open_profile()  # board is already linked: skip straight to the items

    def current_profile(self) -> hypixel.Profile | None:
        i = self.profile_combo.currentIndex()
        return self.profiles[i] if 0 <= i < len(self.profiles) else None

    def on_profile_changed(self):
        p = self.current_profile()
        if not p:
            return
        if self.mode == "new":
            self.player_board_name.setText(f"{self.player.name} ({p.name})")
        if hypixel.inventory_api_enabled(p.member):
            self.profile_note.setText("Inventory, ender chest, backpacks and personal vault will be loaded.")
            self.profile_note.setStyleSheet("")
        else:
            self.profile_note.setText("This profile's inventory API is turned off, so its storage can't be read. "
                                      "In Skyblock open the Skyblock Menu → Settings → API Settings and enable "
                                      "Inventory API, wait a few minutes, then try again.")
            self.profile_note.setStyleSheet(f"color: {theme.AMBER};")

    def open_profile(self):
        p = self.current_profile()
        if not p:
            return
        self.groups = hypixel.extract_storage(p.member)
        if not self.groups:
            self.status.setStyleSheet(f"color: {theme.AMBER};")
            self.status.setText("No items found in this profile's storage (or its inventory API is off).")
            return
        self.fill_tree()
        self.show_page(P_PICK)

    # ------------------------------------------------------------ item picker
    def fill_tree(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        for label_, items in self.groups:
            top = QTreeWidgetItem([label_, str(len(items)), ""])
            top.setFlags(top.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
            top.setCheckState(0, Qt.CheckState.Unchecked)
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            for it in items:
                child = QTreeWidgetItem([it.name, fmt_qty(it.count), it.tag])
                child.setFlags(child.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                child.setCheckState(0, Qt.CheckState.Unchecked)
                child.setForeground(0, QBrush(QColor(theme.rarity_color(it.rarity))))
                child.setForeground(2, QBrush(QColor(theme.FAINT)))
                child.setData(0, Qt.ItemDataRole.UserRole, it)
                top.addChild(child)
            self.tree.addTopLevelItem(top)
            top.setExpanded(len(items) <= 40)
        self.tree.blockSignals(False)
        self.update_pick_count()

    def iter_children(self):
        it = QTreeWidgetItemIterator(self.tree)
        while it.value():
            node = it.value()
            if node.parent() is not None:
                yield node
            it += 1

    def checked_items(self):
        return [n.data(0, Qt.ItemDataRole.UserRole) for n in self.iter_children()
                if n.checkState(0) == Qt.CheckState.Checked]

    def check_all(self, on: bool):
        state = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                if not top.child(j).isHidden():
                    top.child(j).setCheckState(0, state)

    def filter_tree(self, text: str):
        t = text.strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            visible = 0
            for j in range(top.childCount()):
                ch = top.child(j)
                show = not t or t in ch.text(0).lower() or t in ch.text(2).lower()
                ch.setHidden(not show)
                visible += show
            top.setHidden(visible == 0)
            if t:
                top.setExpanded(True)

    def update_pick_count(self):
        items = self.checked_items()
        n = sum(i.count for i in items)
        self.pick_count.setText(f"{len(items)} selected ({fmt_qty(n)} items in total)" if items
                                else "Nothing selected yet.")

    # ------------------------------------------------------------ costs
    def grouped_selection(self):
        rows = OrderedDict()
        for it in self.checked_items():
            key = it.tag if self.combine.isChecked() else f"{it.container}:{it.slot}"
            r = rows.get(key)
            if r is None:
                rows[key] = {"name": it.name, "tag": it.tag, "qty": it.count, "rarity": it.rarity,
                             "sources": [it.container]}
            else:
                r["qty"] += it.count
                if it.container not in r["sources"]:
                    r["sources"].append(it.container)
        return list(rows.values())

    def fill_cost_table(self):
        self.cost_rows = self.grouped_selection()
        t = self.cost_tbl
        t.setRowCount(len(self.cost_rows))
        for r, row in enumerate(self.cost_rows):
            name = QTableWidgetItem(row["name"])
            name.setForeground(QBrush(QColor(theme.rarity_color(row["rarity"]))))
            t.setItem(r, 0, name)
            q = QTableWidgetItem(fmt_qty(row["qty"]))
            q.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            t.setItem(r, 1, q)
            src = ", ".join(row["sources"])
            t.setItem(r, 2, QTableWidgetItem(src if len(src) < 28 else src[:27] + "…"))
            mode = QComboBox()
            mode.addItems(["Per item", "For all"])
            t.setCellWidget(r, 3, mode)
            amt = QLineEdit()
            amt.setPlaceholderText("e.g. 12.5m")
            t.setCellWidget(r, 4, amt)
            row["mode"], row["amt"] = mode, amt
        if self.mode == "new":
            self.subtitle.setText(f"{len(self.cost_rows)} investment(s) will be created on “"
                                  f"{self.player_board_name.text().strip() or 'this board'}”.")
        else:
            self.subtitle.setText(f"{len(self.cost_rows)} investment(s) will be added to “{self.board.name}”.")
        self.subtitle.show()

    def unit_changed(self):
        self.ctx.store.settings["plain_unit"] = self.cost_unit.currentData()
        self.ctx.store.save()

    def finish(self):
        today = date.today().isoformat()
        invs = []
        for i, row in enumerate(self.cost_rows):
            text = row["amt"].text().strip()
            cost = None
            if text:
                try:
                    v = parse_coins(text, self.cost_unit.currentData())
                except ValueError:
                    self.status.setStyleSheet(f"color: {theme.RED};")
                    self.status.setText(f"Row {i + 1} ({row['name']}): “{text}” isn't a valid amount.")
                    row["amt"].setFocus()
                    return
                cost = v / max(row["qty"], 1) if row["mode"].currentIndex() == 1 else v
            if cost is not None and cost < 1_000 and not getattr(self, "_unit_confirmed", False):
                ans = QMessageBox.question(self, APP, f"“{row['name']}” works out to only {cost:g} coins each. "
                                                      "Are your amounts in coins?\n\nChoose No to switch "
                                                      "“Plain numbers are in” to millions first.")
                if ans != QMessageBox.StandardButton.Yes:
                    return
                self._unit_confirmed = True
            invs.append(Investment(id=new_id(), name=row["name"], tag=row["tag"], qty=row["qty"], cost_per=cost,
                                   date=today, rarity=row["rarity"], source=", ".join(row["sources"])))
        p = self.current_profile()
        if self.mode == "new":
            name = self.player_board_name.text().strip() or f"{self.player.name} ({p.name})"
            b = Board(id=new_id(), name=name, kind="player", color=self.player_color.value,
                      player_name=self.player.name, player_uuid=self.player.uuid,
                      profile_id=p.id, profile_name=p.name, created=now_iso())
            b.investments = invs
            self.ctx.store.add_board(b)
            self.result_board = b
        else:
            b = self.board
            b.investments.extend(invs)
            if not b.player_uuid:  # first time linking a player to this board
                b.kind = "player"
                b.player_name, b.player_uuid = self.player.name, self.player.uuid
                b.profile_id, b.profile_name = p.id, p.name
            self.ctx.store.save()
            self.result_board = b
        self.added = invs
        missing = sum(1 for x in invs if x.cost_per is None)
        if missing:
            self.ctx.toast(f"{missing} item(s) have no cost yet — edit them when you know what you paid.", "info")
        self.accept()
