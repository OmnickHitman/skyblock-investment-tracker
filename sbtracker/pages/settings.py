"""Settings page."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                               QMessageBox, QVBoxLayout, QWidget)

from .. import io_formats
from ..util import UNIT_LABELS
from ..widgets import button, label
from .common import ApiKeyPanel, scroll_page

DURATIONS = [("1 day", "day"), ("1 week", "week"), ("1 month (recommended)", "month"), ("All time", "full")]
MODES = [("Average price over the window", "average"), ("Median price over the window", "median"),
         ("Most recent price", "latest")]
AUTO = [("Off", 0), ("Every 15 minutes", 15), ("Every 30 minutes", 30), ("Every hour", 60)]


class SettingsPage(QWidget):
    back = Signal()
    tutorial = Signal()
    changed = Signal()

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        s = ctx.store.settings
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        page, v = scroll_page(820)
        lay.addWidget(page)
        top = QHBoxLayout()
        top.addWidget(button("Back", "back", "ghost", slot=self.back.emit))
        top.addStretch(1)
        v.addLayout(top)
        v.addWidget(label("Settings", "h2"))

        prices = QFrame()
        prices.setObjectName("panel")
        pl = QVBoxLayout(prices)
        pl.setContentsMargins(20, 18, 20, 18)
        pl.setSpacing(12)
        pl.addWidget(label("Prices", "h3"))
        form = QFormLayout()
        form.setVerticalSpacing(12)
        form.setHorizontalSpacing(18)
        self.duration = QComboBox()
        for t, val in DURATIONS:
            self.duration.addItem(t, val)
        self.duration.setCurrentIndex(max(0, self.duration.findData(s["duration"])))
        self.mode = QComboBox()
        for t, val in MODES:
            self.mode.addItem(t, val)
        self.mode.setCurrentIndex(max(0, self.mode.findData(s["value_mode"])))
        self.tax = QDoubleSpinBox()
        self.tax.setRange(0, 25)
        self.tax.setSingleStep(0.5)
        self.tax.setSuffix(" %")
        self.tax.setValue(float(s["tax"]))
        self.on_open = QCheckBox("Refresh a board's prices when I open it (if older than 15 minutes)")
        self.on_open.setChecked(bool(s.get("refresh_on_open", True)))
        self.auto = QComboBox()
        for t, val in AUTO:
            self.auto.addItem(t, val)
        self.auto.setCurrentIndex(max(0, self.auto.findData(s["auto_minutes"])))
        form.addRow("Price window", self.duration)
        form.addRow("Value items by", self.mode)
        form.addRow("Selling fees", self.tax)
        self.unit = QComboBox()
        for key, text in UNIT_LABELS:
            self.unit.addItem(text, key)
        self.unit.setCurrentIndex(max(0, self.unit.findData(s.get("plain_unit", "coins"))))
        form.addRow("Plain numbers mean", self.unit)
        form.addRow("Auto-refresh open board", self.auto)
        pl.addLayout(form)
        pl.addWidget(self.on_open)
        pl.addWidget(label("“Plain numbers mean” decides how an amount like 12.5 is read when you type it without "
                           "k, m or b — set it to millions if that's how you think in coins. It also sets the "
                           "default in the add, sale and import screens.", "small", wrap=True))
        pl.addWidget(label("“Price window” and “Value items by” decide how each item's current price is worked out "
                           "from SkyCofl's sales history. Selling fees are taken off sale and market prices in "
                           "profit figures; leave it at 0 to ignore fees.", "small", wrap=True))
        v.addWidget(prices)

        self.key_panel = ApiKeyPanel(ctx)
        v.addWidget(self.key_panel)

        misc = QFrame()
        misc.setObjectName("panel")
        ml = QVBoxLayout(misc)
        ml.setContentsMargins(20, 18, 20, 18)
        ml.setSpacing(10)
        ml.addWidget(label("Help and data", "h3"))
        row = QHBoxLayout()
        row.addWidget(button("Replay the tutorial", "help", slot=self.tutorial.emit))
        row.addWidget(button("Back up all boards…", "download", slot=self.backup))
        row.addWidget(button("Open data folder", "folder",
                             slot=lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(ctx.store.dir)))))
        row.addStretch(1)
        ml.addLayout(row)
        ml.addWidget(label(f"Boards and your API key are saved on this computer in {ctx.store.dir}", "small",
                           wrap=True))
        from .. import __version__
        ml.addWidget(label(f"Version {__version__}", "faint"))
        v.addWidget(misc)
        v.addStretch(1)

        for w in (self.duration, self.mode, self.auto, self.unit):
            w.currentIndexChanged.connect(lambda *_: self.save())
        self.tax.valueChanged.connect(lambda *_: self.save())
        self.on_open.toggled.connect(lambda *_: self.save())

    def reload(self):
        """Pick up values changed elsewhere (e.g. the unit chosen in a dialog)."""
        self.unit.blockSignals(True)
        self.unit.setCurrentIndex(max(0, self.unit.findData(self.ctx.store.settings.get("plain_unit", "coins"))))
        self.unit.blockSignals(False)
        self.key_panel.reload()

    def backup(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose a folder for the backup", str(Path.home()))
        if not folder:
            return
        target = Path(folder) / f"Skyblock Tracker backup {datetime.now():%Y-%m-%d %H%M}"
        try:
            files = io_formats.backup_all(self.ctx.store.boards, target)
        except OSError as e:
            QMessageBox.warning(self, "Backup", f"Couldn't write the backup: {e}")
            return
        self.ctx.toast(f"Saved {len(files)} board(s) to “{target.name}”. Each file can be imported again.",
                       "success")

    def save(self):
        s = self.ctx.store.settings
        price_changed = (s["duration"], s["value_mode"]) != (self.duration.currentData(), self.mode.currentData())
        s["duration"] = self.duration.currentData()
        s["value_mode"] = self.mode.currentData()
        s["tax"] = self.tax.value()
        s["refresh_on_open"] = self.on_open.isChecked()
        s["auto_minutes"] = self.auto.currentData()
        s["plain_unit"] = self.unit.currentData()
        if price_changed:  # cached prices were computed with the old window/method
            for b in self.ctx.store.boards:
                b.last_refresh = ""
        self.ctx.store.save()
        self.changed.emit()
