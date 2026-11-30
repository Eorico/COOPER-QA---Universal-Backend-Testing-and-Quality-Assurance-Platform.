"""Colours, light/dark palettes and the application stylesheet.

Pixel-art look in yellow, white and black: a pixel font (VT323, bundled, SIL OFL), square chunky borders, flat
fills, hard drop shadows and segmented bars. Light mode uses white paper; dark mode uses charcoal.
Green / red / amber appear only as result signals.

The module-level colour names (TEXT, MUTED, GREEN, ...) always hold the active palette, so painting
code can read them at paint time. Widgets that bake colours in at build time listen to ``notifier.changed``.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from PyQt5.QtCore import QObject, pyqtSignal

from core.models import Severity, Status
from ui import pixel

ASSETS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "assets"


def asset(name: str) -> str:
    return (ASSETS / name).as_posix()


# Brand colours shared by both modes
YELLOW = "#ffc91f"
YELLOW_LIGHT = "#fff1a8"
YELLOW_DEEP = "#e9a800"
GOLD_EDGE = "#8f6b00"
BLACK = "#121212"
WHITE = "#ffffff"

PALETTES = {
    "light": {
        "PAPER": "#f3f1ea", "PANEL": "#ffffff", "BORDER": "#b9b4a5", "TEXT": "#161616", "MUTED": "#5c574b",
        "ACCENT": "#9a6f00", "GREEN": "#1d8a4b", "RED": "#c5282c", "AMBER": "#b36f00", "VIOLET": "#3b3b3b",
        "GREY": "#8a8578", "CRITICAL": "#8d0f1c",
        "CARD_TOP": "#fffdf6", "CARD_BOTTOM": "#f4f2ea", "CARD_EDGE": "#9d9785", "CARD_LIGHT": "#dcd8cc",
        "FIELD_TOP": "#dedbd1", "FIELD": "#ffffff", "FIELD_EDGE": "#9c978a", "FIELD_EDGE_TOP": "#7c776b",
        "TABLE_ALT": "#fbf7e4", "GRID": "#e4e0d2", "TRACK": "#dedbd1", "TRACK_EDGE": "#c2bdb0",
        "BTN_1": "#fff6c4", "BTN_2": "#ffffff", "BTN_3": "#e2e2e2", "BTN_4": "#cfcfcf", "BTN_EDGE": "#8b8b8b",
        "BTN_SHADOW": "#6b6b6b", "BTN_TEXT": "#141414", "BTN_DISABLED": "#e7e5de", "BTN_DISABLED_TEXT": "#a39f93",
        "BANNER_TOP": "#fff8cf", "BANNER_BOTTOM": "#ffe680", "BANNER_EDGE": "#c9a100", "BANNER_TEXT": "#161616",
        "DIAL_TOP": "#ffffff", "DIAL_BOTTOM": "#e9e5d8", "DIAL_TRACK": "#cfcabb",
        "DESK": "#d9d4c4", "CANVAS": "#f8f6ef",
    },
    "dark": {
        "PAPER": "#1b1a17", "PANEL": "#262420", "BORDER": "#3f3b33", "TEXT": "#f1ede2", "MUTED": "#a9a28f",
        "ACCENT": "#ffd23d", "GREEN": "#3ccf7f", "RED": "#ff6464", "AMBER": "#ffb13b", "VIOLET": "#cfc9b8",
        "GREY": "#8f8a7c", "CRITICAL": "#ff4d7a",
        "CARD_TOP": "#2e2c27", "CARD_BOTTOM": "#24221e", "CARD_EDGE": "#0b0a09", "CARD_LIGHT": "#46423a",
        "FIELD_TOP": "#0e0d0c", "FIELD": "#1d1c19", "FIELD_EDGE": "#0a0a09", "FIELD_EDGE_TOP": "#000000",
        "TABLE_ALT": "#2a2824", "GRID": "#36332c", "TRACK": "#22201d", "TRACK_EDGE": "#121110",
        "BTN_1": "#55514a", "BTN_2": "#3a3732", "BTN_3": "#34312c", "BTN_4": "#262420", "BTN_EDGE": "#0d0c0b",
        "BTN_SHADOW": "#000000", "BTN_TEXT": "#f1ede2", "BTN_DISABLED": "#2a2825", "BTN_DISABLED_TEXT": "#6d685c",
        "BANNER_TOP": "#3d3416", "BANNER_BOTTOM": "#2c260f", "BANNER_EDGE": "#8f6b00", "BANNER_TEXT": "#ffe9a0",
        "DIAL_TOP": "#3b3934", "DIAL_BOTTOM": "#24221f", "DIAL_TRACK": "#4b473f",
        "DESK": "#11100e", "CANVAS": "#22201c",
    },
}

MODE = "light"
STATUS_COLOR: dict = {}
SEVERITY_COLOR: dict = {}


class _Notifier(QObject):
    changed = pyqtSignal(str)


notifier = _Notifier()


def system_prefers_dark() -> bool:
    """Windows 'app mode' setting; read only, nothing is written."""
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def set_mode(mode: str) -> None:
    """Switch the active palette (module globals) without touching any widget."""
    global MODE
    MODE = mode if mode in PALETTES else "light"
    g = globals()
    g.update(PALETTES[MODE])
    g["BG"] = g["PAPER"]
    STATUS_COLOR.clear()
    STATUS_COLOR.update({Status.PASSED: g["GREEN"], Status.FAILED: g["RED"], Status.WARNING: g["AMBER"],
                         Status.NOT_TESTED: g["GREY"], Status.INCONCLUSIVE: g["VIOLET"]})
    SEVERITY_COLOR.clear()
    SEVERITY_COLOR.update({Severity.CRITICAL: g["CRITICAL"], Severity.HIGH: g["RED"], Severity.MEDIUM: g["AMBER"],
                           Severity.LOW: g["ACCENT"], Severity.INFO: g["GREY"]})


def is_dark() -> bool:
    return MODE == "dark"


def apply(app, mode: str) -> None:
    """Switch palette, restyle the whole application and tell listening widgets."""
    from PyQt5.QtGui import QFont
    pixel.load_fonts(asset)
    app.setFont(QFont(pixel.UI_FAMILY, round(11 * pixel.FONT_SCALE)))
    set_mode(mode)
    app.setStyleSheet(stylesheet())
    notifier.changed.emit(MODE)


def score_color(score) -> str:
    if score is None:
        return GREY
    return GREEN if score >= 80 else (ACCENT if is_dark() else YELLOW_DEEP) if score >= 60 else RED


def stylesheet() -> str:
    """Pixel-art look: pixel fonts, square corners, chunky black borders, flat fills and hard shadows."""
    c = PALETTES[MODE]
    dark = MODE == "dark"
    btn = c["BTN_2"]
    btn_hover = c["BTN_1"]
    ink = "#000000"
    shadow = "#000000" if not dark else "#000000"
    font = f'"{pixel.UI_FAMILY}", "Segoe UI", sans-serif'
    mono = f'"{pixel.MONO_FAMILY}", Consolas, monospace'
    css = f"""
* {{ font-family: {font}; font-size: 11pt; color: {c['TEXT']}; }}
QMainWindow, QWidget#page {{ background: {c['PAPER']}; }}

/* ---- black sidebar (same in both modes) ---- */
QWidget#sidebar {{ background: #121212; border-right: 4px solid {YELLOW}; }}
QWidget#sidebar QLabel {{ color: #f4f4f4; background: transparent; }}
QWidget#sidebar QLabel#brand {{ font-size: 18pt; font-weight: 700; color: {YELLOW}; }}
QWidget#sidebar QLabel#tagline {{ color: #d9d2b8; font-size: 8.5pt; }}
QWidget#sidebar QLabel#navSection {{ color: #8f8873; font-size: 9pt; font-weight: 700; letter-spacing: 2px;
                                     padding: 8px 0 2px 10px; }}
QWidget#sidebar QLabel#catSays {{ color: {YELLOW_LIGHT}; font-size: 10.5pt; }}
QWidget#sidebar QPushButton#segL, QWidget#sidebar QPushButton#segR {{ background: #262626; color: #d6d0bd;
    border: 2px solid #000; border-bottom: 4px solid #000; padding: 4px 8px; border-radius: 0; }}
QWidget#sidebar QPushButton#segL {{ border-right: 1px solid #000; }}
QWidget#sidebar QPushButton#segL:hover, QWidget#sidebar QPushButton#segR:hover {{ background: #3a3a3a; color: #ffffff; }}
QWidget#sidebar QPushButton#segL:checked, QWidget#sidebar QPushButton#segR:checked {{ background: {YELLOW};
    color: #000000; font-weight: 700; }}

QLabel#muted {{ color: {c['MUTED']}; font-size: 10pt; }}
QLabel#pageTitle {{ font-size: 21pt; font-weight: 700; }}
QLabel#pageSubtitle {{ color: {c['MUTED']}; }}
QLabel#sectionTitle {{ font-size: 13pt; font-weight: 700; }}
QLabel#heroTitle {{ font-size: 18pt; font-weight: 700; }}
QLabel#kicker {{ color: {c['ACCENT']}; font-size: 9pt; font-weight: 700; letter-spacing: 3px; }}
QLabel#statValue {{ font-size: 24pt; font-weight: 700; }}
QLabel#statLabel {{ color: {c['MUTED']}; font-size: 10pt; }}
QLabel#chip {{ background: {c['FIELD']}; border: 2px solid {ink}; padding: 1px 8px; color: {c['TEXT']}; font-size: 9.5pt; }}
QLabel#stepNumber, QFrame#card QLabel#stepNumber {{ background: {YELLOW}; color: #000; border: 2px solid #000; border-bottom: 4px solid #000;
                    font-weight: 700; font-size: 13pt; min-width: 28px; max-width: 28px; min-height: 26px; max-height: 26px; }}
QLabel#stepNumberDone, QFrame#card QLabel#stepNumberDone {{ background: #121212; color: {YELLOW}; border: 2px solid #000; border-bottom: 4px solid #000;
                        font-weight: 700; font-size: 13pt; min-width: 28px; max-width: 28px; min-height: 26px; max-height: 26px; }}

/* ---- cards with a hard pixel shadow ---- */
QFrame#card {{ background: {c['CARD_TOP']}; border: 2px solid {ink}; border-right: 5px solid {shadow};
              border-bottom: 5px solid {shadow}; border-radius: 0; }}
QFrame#card QLabel, QFrame#card QCheckBox {{ background: transparent; }}
QFrame#heroCard {{ background: #141414; border: 2px solid #000; border-right: 5px solid {YELLOW_DEEP};
                  border-bottom: 5px solid {YELLOW_DEEP}; }}
QFrame#heroCard QLabel {{ color: #f4f1e6; background: transparent; }}
QFrame#heroCard QLabel#muted {{ color: #bdb59b; }}
QFrame#heroCard QLabel#kicker {{ color: {YELLOW}; }}
QFrame#heroCard QLabel#chip {{ background: #262626; border: 2px solid #4a4a4a; color: #e8e1c6; }}
QFrame#paperDesk {{ background: {c['DESK']}; border: 2px solid {ink}; border-right: 5px solid {shadow};
                   border-bottom: 5px solid {shadow}; }}
QFrame#banner {{ background: {c['BANNER_TOP']}; border: 2px solid {ink}; border-bottom: 5px solid {ink}; }}
QFrame#banner QLabel {{ color: {c['BANNER_TEXT']}; background: transparent; }}
QFrame#warnBanner {{ background: #121212; border: 2px solid {YELLOW}; border-bottom: 5px solid {YELLOW}; }}
QFrame#warnBanner QLabel {{ color: {YELLOW_LIGHT}; background: transparent; }}

/* ---- chunky pixel buttons ---- */
QPushButton {{ background: {btn}; border: 2px solid {ink}; border-bottom: 5px solid {ink}; border-radius: 0;
              padding: 5px 14px; color: {c['BTN_TEXT']}; font-weight: 700; }}
QPushButton:hover {{ background: {btn_hover}; }}
QPushButton:pressed {{ border-bottom: 2px solid {ink}; margin-top: 3px; }}
QPushButton:disabled {{ background: {c['BTN_DISABLED']}; color: {c['BTN_DISABLED_TEXT']}; border-color: {c['BORDER']}; }}
QPushButton:checked {{ background: {YELLOW_LIGHT}; color: #000; }}
QPushButton#primary {{ background: {YELLOW}; color: #000000; }}
QPushButton#primary:hover {{ background: #ffd84d; }}
QPushButton#primary:disabled {{ background: {'#4a4328' if dark else '#efe6bd'}; color: {'#8d8360' if dark else '#a59b6f'};
                               border-color: {c['BORDER']}; }}
QPushButton#danger {{ background: #121212; color: {YELLOW}; border-color: #000; }}
QPushButton#danger:hover {{ background: #2a2a2a; color: #ffffff; }}
QPushButton#danger:disabled {{ background: #3d3d3d; color: #8d8d8d; border-color: #3d3d3d; }}
QPushButton#nav {{ background: transparent; border: 2px solid transparent; padding: 4px 10px; margin: 0;
                  text-align: left; color: #dcdcdc; font-size: 9.8pt; font-weight: 400; }}
QPushButton#nav:hover {{ background: #2a2a2a; border: 2px solid #3d3d3d; color: #ffffff; }}
QPushButton#nav:checked {{ background: {YELLOW}; border: 2px solid #000000; border-bottom: 4px solid #6e5200;
                          color: #000000; font-weight: 700; }}
QPushButton#nav:pressed {{ margin-top: 0; }}

/* ---- inset fields ---- */
QLineEdit, QSpinBox, QComboBox, QTextBrowser, QTextEdit {{
    background: {c['FIELD']}; border: 2px solid {ink}; border-top: 4px solid {ink}; border-radius: 0;
    padding: 4px 8px; color: {c['TEXT']}; selection-background-color: {YELLOW}; selection-color: #000000; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {YELLOW_DEEP}; }}
QComboBox::drop-down {{ border-left: 2px solid {ink}; width: 22px; background: {YELLOW}; }}
QComboBox QAbstractItemView {{ background: {c['FIELD']}; border: 2px solid {ink};
                              selection-background-color: {YELLOW}; selection-color: #000000; }}
QPlainTextEdit#log {{ background: #0a0a0a; color: #ffd95a; border: 2px solid #000000; border-top: 4px solid #000000;
                     padding: 6px 8px; font-family: {mono}; font-size: 10.5pt;
                     selection-background-color: {YELLOW}; selection-color: #000; }}
QCheckBox {{ spacing: 9px; font-weight: 700; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 2px solid {ink}; background: {c['FIELD']}; }}
QCheckBox::indicator:hover {{ background: {YELLOW_LIGHT}; }}
QCheckBox::indicator:checked {{ background: {YELLOW}; image: url("{asset('check.png')}"); }}
QCheckBox::indicator:disabled {{ background: {c['BTN_DISABLED']}; border-color: {c['BORDER']}; }}

/* ---- progress: black groove, segmented yellow blocks ---- */
QProgressBar {{ background: #000000; border: 2px solid #000000; min-height: 18px; max-height: 18px;
               text-align: center; font-size: 9pt; font-weight: 700; color: #ffffff; }}
QProgressBar::chunk {{ background: {YELLOW}; width: 12px; margin: 2px 1px; }}

/* ---- tables ---- */
QTableWidget, QTreeWidget, QListWidget {{ background: {c['FIELD']}; alternate-background-color: {c['TABLE_ALT']};
    border: 2px solid {ink}; border-radius: 0; gridline-color: {c['GRID']}; outline: none; color: {c['TEXT']}; }}
QTableWidget::item, QTreeWidget::item, QListWidget::item {{ padding: 4px 6px; border: none; }}
QTableWidget::item:selected, QTreeWidget::item:selected, QListWidget::item:selected {{ background: {YELLOW_LIGHT}; color: #000000; }}
QListWidget#outline {{ background: transparent; border: none; }}
QListWidget#outline::item {{ padding: 5px 6px; }}
QListWidget#outline::item:hover {{ background: {c['TABLE_ALT']}; }}
QHeaderView::section {{ background: #121212; color: {YELLOW}; border: none; border-right: 2px solid #000;
                        border-bottom: 2px solid #000; padding: 5px 8px; font-weight: 700; }}
QTableCornerButton::section {{ background: #121212; border: none; }}

/* ---- square folder tabs ---- */
QTabWidget::pane {{ border: none; border-top: 4px solid {ink if not dark else YELLOW_DEEP}; }}
QTabBar::tab {{ background: {btn}; color: {c['BTN_TEXT']}; border: 2px solid {ink}; border-bottom: none;
               padding: 7px 16px; margin-right: 4px; font-weight: 700; }}
QTabBar::tab:hover {{ background: {btn_hover}; }}
QTabBar::tab:selected {{ background: {YELLOW}; color: #000000; }}
QTabWidget#compact QTabBar::tab {{ padding: 5px 10px; margin-right: 2px; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: {c['TRACK']}; width: 14px; margin: 0; border-left: 2px solid {ink}; }}
QScrollBar::handle:vertical {{ background: #121212; border: 2px solid {YELLOW_DEEP}; min-height: 30px; margin: 2px; }}
QScrollBar::handle:vertical:hover {{ background: {YELLOW}; }}
QScrollBar:horizontal {{ background: {c['TRACK']}; height: 14px; margin: 0; border-top: 2px solid {ink}; }}
QScrollBar::handle:horizontal {{ background: #121212; border: 2px solid {YELLOW_DEEP}; min-width: 30px; margin: 2px; }}
QScrollBar::handle:horizontal:hover {{ background: {YELLOW}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: {c['PAPER']}; }}
QToolTip {{ background: #fff6c2; color: #000000; border: 2px solid #000000; padding: 4px; font-family: {font}; }}
QMessageBox, QDialog {{ background: {c['PAPER']}; }}
QStatusBar {{ background: #121212; border-top: 4px solid {YELLOW}; }}
QStatusBar, QStatusBar QLabel {{ color: #e8e2c8; font-size: 10pt; }}
QStatusBar::item {{ border: none; }}
"""
    return re.sub(r"font-size: ([0-9.]+)pt", lambda m: f"font-size: {float(m.group(1)) * pixel.FONT_SCALE:.1f}pt", css)


set_mode("light")
