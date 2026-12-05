"""'How to import your sheets' page: the exact format, ready to copy for an AI assistant."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget

from .. import io_formats, theme
from ..widgets import button, label
from .common import scroll_page


class HowToPage(QWidget):
    back = Signal()
    import_board = Signal()

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        page, v = scroll_page(900)
        lay.addWidget(page)
        top = QHBoxLayout()
        top.addWidget(button("Back", "back", "ghost", slot=self.back.emit))
        top.addStretch(1)
        v.addLayout(top)
        v.addWidget(label("How to import your sheets", "h2"))
        v.addWidget(label("Already tracking investments in Excel or Google Sheets? Convert the sheet into this "
                          "app's import format — by hand, or let an AI assistant do it.", "muted", wrap=True))

        steps = QFrame()
        steps.setObjectName("panel")
        sl = QVBoxLayout(steps)
        sl.setContentsMargins(20, 18, 20, 18)
        sl.setSpacing(14)
        for n, (title, body, actions) in enumerate([
            ("Copy the instructions",
             "They include the full format below plus rules that stop the assistant from merging rows or "
             "inventing numbers.",
             [("Copy instructions for an AI assistant", "file", "primary", self.copy_prompt),
              ("Copy the format only", None, None, self.copy_spec)]),
            ("Send them with your sheet",
             "Paste the instructions into ChatGPT, Gemini or any assistant and attach your .xlsx or .csv "
             "(or paste the cells).", []),
            ("Bring the answer back",
             "Paste the reply straight into the importer, or save it as a .csv file and choose it there. "
             "You'll see a preview with any problems before anything is added.",
             [("Import a board", "download", None, self.import_board.emit)]),
        ], start=1):
            row = QHBoxLayout()
            row.setSpacing(14)
            num = label(str(n))
            num.setFixedSize(30, 30)
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setStyleSheet(f"background: {theme.GOLD}; color: {theme.GOLD_INK}; border-radius: 15px; "
                              "font-weight: 700;")
            row.addWidget(num, 0, Qt.AlignmentFlag.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(6)
            col.addWidget(label(title, "h3"))
            col.addWidget(label(body, "muted", wrap=True))
            if actions:
                ar = QHBoxLayout()
                for text, ic, kind, slot in actions:
                    ar.addWidget(button(text, ic, kind, slot=slot))
                ar.addStretch(1)
                col.addLayout(ar)
            row.addLayout(col, 1)
            sl.addLayout(row)
        v.addWidget(steps)

        spec = QFrame()
        spec.setObjectName("panel")
        pl = QVBoxLayout(spec)
        pl.setContentsMargins(20, 18, 20, 18)
        pl.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(label("The import format", "h3"))
        head.addStretch(1)
        head.addWidget(button("Save a template file…", "download", "ghost", slot=self.save_template))
        pl.addLayout(head)
        self.text = QPlainTextEdit(io_formats.SPEC_TEXT)
        self.text.setReadOnly(True)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSizeF(9.5)
        self.text.setFont(mono)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        lines = io_formats.SPEC_TEXT.count("\n") + 2
        self.text.setMinimumHeight(min(lines * 17 + 24, 1400))
        pl.addWidget(self.text)
        v.addWidget(spec)
        v.addStretch(1)

    def copy_prompt(self):
        QGuiApplication.clipboard().setText(io_formats.AI_PROMPT)
        self.ctx.toast("Instructions copied. Paste them into your AI assistant with your sheet.", "success")

    def copy_spec(self):
        QGuiApplication.clipboard().setText(io_formats.SPEC_TEXT)
        self.ctx.toast("Format copied to the clipboard.", "success")

    def save_template(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save template", str(Path.home() / "board-template.csv"),
                                              "CSV (*.csv)")
        if path:
            Path(path).write_text(io_formats.TEMPLATE_CSV, "utf-8-sig")
            self.ctx.toast(f"Saved {Path(path).name}.", "success")
