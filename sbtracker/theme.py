"""Colors, stylesheet and SVG icons."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QFont, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# Deep "ender" indigo base, coin-gold accent, Skyblock rarity colors for items.
BG = "#14121f"
PANEL = "#1b1929"
RAISED = "#232036"
HOVER = "#2c2843"
LINE = "#332f4d"
TEXT = "#efedf8"
MUTED = "#a19cc0"
FAINT = "#6f6a8f"
GOLD = "#f2b632"
GOLD_HI = "#ffc84d"
GOLD_INK = "#241a04"
GREEN = "#5fe08f"
RED = "#ff6f7d"
AMBER = "#ffb454"
BLUE = "#7aa7ff"

RARITY_COLORS = {
    "COMMON": "#e8e6f0", "UNCOMMON": "#6fe58a", "RARE": "#6f8cff", "EPIC": "#bb6bff",
    "LEGENDARY": "#ffb12e", "MYTHIC": "#ff70d9", "DIVINE": "#55e6f5", "SPECIAL": "#ff6b6b",
    "VERY SPECIAL": "#ff6b6b", "ULTIMATE": "#d94545", "ADMIN": "#d94545",
}
CHART_PALETTE = ["#f2b632", "#a97cff", "#3fd0c9", "#ff7aa8", "#6aa5ff", "#9be36b",
                 "#ff9b54", "#c9b8ff", "#5fe0b3", "#8d88aa"]


def rarity_color(r: str) -> str:
    return RARITY_COLORS.get((r or "").upper(), TEXT)


def tone_color(t: str | None) -> str:
    return {"pos": GREEN, "neg": RED}.get(t, TEXT)


def app_font() -> QFont:
    f = QFont()
    f.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Inter", "SF Pro Text", "Helvetica Neue",
                   "Noto Sans", "Arial"])
    f.setPointSizeF(10)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


QSS = f"""
* {{ color: {TEXT}; outline: none; }}
QMainWindow, QDialog {{ background: {BG}; }}
QWidget#page, QWidget#pageInner {{ background: {BG}; }}
QLabel {{ background: transparent; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE}; padding: 6px 8px; border-radius: 6px; }}

QLabel#h1 {{ font-size: 26pt; font-weight: 700; letter-spacing: -0.5px; }}
QLabel#h2 {{ font-size: 17pt; font-weight: 650; letter-spacing: -0.2px; }}
QLabel#h3 {{ font-size: 12pt; font-weight: 650; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#faint {{ color: {FAINT}; }}
QLabel#small {{ color: {MUTED}; font-size: 9pt; }}
QLabel#statValue {{ font-size: 18pt; font-weight: 700; }}
QLabel#statLabel {{ color: {MUTED}; font-size: 9pt; }}
QLabel#statSub {{ color: {FAINT}; font-size: 8.5pt; }}
QLabel#badge {{ background: {RAISED}; color: {MUTED}; border: 1px solid {LINE}; border-radius: 9px;
                padding: 2px 8px; font-size: 8.5pt; }}
QLabel#warnBadge {{ background: #3a2c12; color: {AMBER}; border-radius: 9px; padding: 2px 8px; font-size: 8.5pt; }}
QLabel#notice {{ background: #2e2414; color: {AMBER}; border: 1px solid #4a3a1c; border-radius: 10px;
                 padding: 9px 14px; }}
QLabel#error {{ color: {RED}; }}
QLabel#ok {{ color: {GREEN}; }}

QFrame#panel {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 14px; }}
QFrame#stat {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 12px; }}
QFrame#boardCard {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 14px; }}
QFrame#boardCard:hover {{ background: {RAISED}; border-color: #443e66; }}
QFrame#row {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 12px; }}
QFrame#row:hover {{ background: {RAISED}; }}
QFrame#topbar {{ background: {BG}; border-bottom: 1px solid {LINE}; }}
QFrame#choice {{ background: {PANEL}; border: 1.5px solid {LINE}; border-radius: 14px; }}
QFrame#choice:hover {{ border-color: {GOLD}; background: {RAISED}; }}
QFrame#hline {{ background: {LINE}; max-height: 1px; min-height: 1px; border: none; }}

QPushButton {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 10px; padding: 8px 14px; }}
QPushButton:hover {{ background: {HOVER}; }}
QPushButton:pressed {{ background: {LINE}; }}
QPushButton:disabled {{ color: {FAINT}; background: {PANEL}; }}
QPushButton:focus {{ border-color: {GOLD}; }}
QPushButton#primary {{ background: {GOLD}; color: {GOLD_INK}; border: none; font-weight: 650; }}
QPushButton#primary:hover {{ background: {GOLD_HI}; }}
QPushButton#primary:disabled {{ background: #5a4a22; color: #2a2210; }}
QPushButton#ghost {{ background: transparent; border: 1px solid transparent; color: {MUTED}; }}
QPushButton#ghost:hover {{ background: {RAISED}; color: {TEXT}; }}
QPushButton#danger {{ color: {RED}; }}
QPushButton#seg {{ background: transparent; border: none; border-radius: 8px; padding: 7px 16px; color: {MUTED}; }}
QPushButton#seg:checked {{ background: {RAISED}; color: {TEXT}; font-weight: 600; }}
QPushButton#seg:hover:!checked {{ color: {TEXT}; }}
QFrame#segBar {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 10px; }}
QPushButton#link {{ background: transparent; border: none; color: {GOLD}; padding: 0; text-align: left; }}
QPushButton#link:hover {{ color: {GOLD_HI}; text-decoration: underline; }}
QPushButton#star {{ background: transparent; border: none; padding: 4px; border-radius: 8px; }}
QPushButton#star:hover {{ background: {HOVER}; }}

QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QDateEdit, QComboBox {{
    background: {PANEL}; border: 1px solid {LINE}; border-radius: 10px; padding: 7px 10px;
    selection-background-color: {GOLD}; selection-color: {GOLD_INK}; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QDateEdit:focus, QComboBox:focus {{ border-color: {GOLD}; }}
QLineEdit#big {{ font-size: 12pt; padding: 10px 14px; }}
QComboBox::drop-down, QDateEdit::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {LINE}; padding: 4px;
    selection-background-color: {HOVER}; selection-color: {TEXT}; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; }}

QTableView, QTreeView, QListView {{ background: {PANEL}; alternate-background-color: #1f1c30;
    border: 1px solid {LINE}; border-radius: 12px; gridline-color: transparent;
    selection-background-color: #3a3258; selection-color: {TEXT}; }}
QTableView::item {{ padding: 4px 6px; }}
QTableView QLineEdit {{ border-radius: 4px; padding: 2px 6px; }}
QTreeView::item {{ padding: 4px 2px; }}
QListView::item {{ padding: 7px 10px; border-radius: 8px; }}
QListView::item:hover {{ background: {RAISED}; }}
QListView::item:selected {{ background: #3a3258; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: {PANEL}; color: {MUTED}; border: none; border-bottom: 1px solid {LINE};
    padding: 9px 6px; font-weight: 600; font-size: 9pt; }}
QTableCornerButton::section {{ background: {PANEL}; border: none; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #4a4470; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {LINE}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ width: 0; height: 0; background: none; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator, QTreeView::indicator, QTableView::indicator {{ width: 16px; height: 16px; border-radius: 5px;
    border: 1px solid #4a4470; background: {BG}; }}
QCheckBox::indicator:checked, QTreeView::indicator:checked, QTableView::indicator:checked {{ background: {GOLD}; border-color: {GOLD}; }}
QTreeView::indicator:indeterminate {{ background: #6b5520; border-color: {GOLD}; }}
QProgressBar {{ background: {RAISED}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }}
QProgressBar::chunk {{ background: {GOLD}; border-radius: 3px; }}
QMenu {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 8px 18px 8px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {HOVER}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 4px 6px; }}
QCalendarWidget QWidget {{ background: {PANEL}; }}
QMessageBox {{ background: {BG}; }}
"""

# ---------------------------------------------------------------------------
# Icons (Lucide-style line icons, MIT licensed shapes)
# ---------------------------------------------------------------------------
_ICONS = {
    "plus": '<path d="M5 12h14"/><path d="M12 5v14"/>',
    "back": '<path d="m15 18-6-6 6-6"/>',
    "next": '<path d="m9 18 6-6-6-6"/>',
    "search": '<circle cx="11" cy="11" r="7.5"/><path d="m21 21-4.3-4.3"/>',
    "star": '<polygon points="12 2.5 15 8.6 21.6 9.5 16.8 14.2 18 20.8 12 17.6 6 20.8 7.2 14.2 2.4 9.5 9 8.6"/>',
    "refresh": '<path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/>',
    "settings": '<path d="M4 7h10"/><path d="M18 7h2"/><circle cx="16" cy="7" r="2"/>'
                '<path d="M4 17h2"/><path d="M10 17h10"/><circle cx="8" cy="17" r="2"/>',
    "help": '<circle cx="12" cy="12" r="9.5"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
    "trash": '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/>'
             '<path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    "edit": '<path d="M17 3a2.85 2.85 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>',
    "home": '<path d="m3 10 9-7 9 7v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M9 22V12h6v10"/>',
    "user": '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    "key": '<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6"/><path d="m15.5 7.5 3 3L22 7l-3-3"/>',
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>',
    "coins": '<circle cx="8" cy="8" r="6"/><path d="M18.09 10.37A6 6 0 1 1 10.34 18"/><path d="M7 6h1v4"/>'
             '<path d="m16.71 13.88.7.71-2.82 2.82"/>',
    "grid": '<rect width="7" height="7" x="3" y="3" rx="1.5"/><rect width="7" height="7" x="14" y="3" rx="1.5"/>'
            '<rect width="7" height="7" x="14" y="14" rx="1.5"/><rect width="7" height="7" x="3" y="14" rx="1.5"/>',
    "more": '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
    "dollar": '<path d="M12 2v20"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/>',
    "file": '<path d="M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5z"/><path d="M14 2v6h6"/>',
    "box": '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4'
           'a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>',
    "chart": '<path d="M3 3v18h18"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>',
    "list": '<path d="M8 6h13"/><path d="M8 12h13"/><path d="M8 18h13"/><path d="M3 6h.01"/>'
            '<path d="M3 12h.01"/><path d="M3 18h.01"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "x": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "eye": '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
    "folder": '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4'
              'a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    "alert": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/>'
             '<path d="M12 9v4"/><path d="M12 17h.01"/>',
    "info": '<circle cx="12" cy="12" r="9.5"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
}


@lru_cache(maxsize=512)
def icon_pixmap(name: str, color: str = TEXT, size: int = 18, filled: bool = False, dpr: float = 2.0) -> QPixmap:
    body = _ICONS.get(name, _ICONS["info"])
    fill = color if filled else "none"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{fill}" stroke="{color}" '
           f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    px = QPixmap(int(size * dpr), int(size * dpr))
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(p, QRectF(0, 0, size * dpr, size * dpr))
    p.end()
    px.setDevicePixelRatio(dpr)
    return px


def icon(name: str, color: str = TEXT, size: int = 18, filled: bool = False) -> QIcon:
    ic = QIcon()
    ic.addPixmap(icon_pixmap(name, color, size, filled), QIcon.Mode.Normal)
    ic.addPixmap(icon_pixmap(name, FAINT, size, filled), QIcon.Mode.Disabled)
    return ic


def stylesheet(asset_dir) -> str:
    """Full stylesheet, plus checkbox tick images written to asset_dir (QSS needs real files)."""
    from pathlib import Path
    d = Path(asset_dir)
    try:
        d.mkdir(parents=True, exist_ok=True)
        tick = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{GOLD_INK}" '
                f'stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>')
        dash = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{GOLD}" '
                f'stroke-width="3.2" stroke-linecap="round"><path d="M6 12h12"/></svg>')
        (d / "tick.svg").write_text(tick, "utf-8")
        (d / "dash.svg").write_text(dash, "utf-8")
    except OSError:
        return QSS
    t, m = (d / "tick.svg").as_posix(), (d / "dash.svg").as_posix()
    return QSS + (f"\nQCheckBox::indicator:checked, QTreeView::indicator:checked, QTableView::indicator:checked "
                  f"{{ image: url({t}); }}"
                  f"\nQTreeView::indicator:indeterminate {{ image: url({m}); background: {BG}; }}\n")
