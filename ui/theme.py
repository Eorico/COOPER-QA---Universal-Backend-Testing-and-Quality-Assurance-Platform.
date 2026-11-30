"""Colours, light/dark palettes and the application stylesheet.

Skeuomorphic look in yellow, white and black: glossy raised buttons, inset fields, bevelled cards and a
black lacquer sidebar. Light mode uses white paper; dark mode uses charcoal leather. Green / red / amber
appear only as result signals.

The module-level colour names (TEXT, MUTED, GREEN, ...) always hold the active palette, so painting
code can read them at paint time. Widgets that bake colours in at build time listen to ``notifier.changed``.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PyQt5.QtCore import QObject, pyqtSignal

from core.models import Severity, Status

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
        "CARD_TOP": "#ffffff", "CARD_BOTTOM": "#f4f2ea", "CARD_EDGE": "#9d9785", "CARD_LIGHT": "#dcd8cc",
        "FIELD_TOP": "#dedbd1", "FIELD": "#ffffff", "FIELD_EDGE": "#9c978a", "FIELD_EDGE_TOP": "#7c776b",
        "TABLE_ALT": "#fbf7e4", "GRID": "#e4e0d2", "TRACK": "#dedbd1", "TRACK_EDGE": "#c2bdb0",
        "BTN_1": "#ffffff", "BTN_2": "#f1f1f1", "BTN_3": "#e2e2e2", "BTN_4": "#cfcfcf", "BTN_EDGE": "#8b8b8b",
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
        "BTN_1": "#5a5750", "BTN_2": "#43403a", "BTN_3": "#34312c", "BTN_4": "#262420", "BTN_EDGE": "#0d0c0b",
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
    set_mode(mode)
    app.setStyleSheet(stylesheet())
    notifier.changed.emit(MODE)


def score_color(score) -> str:
    if score is None:
        return GREY
    return GREEN if score >= 80 else (ACCENT if is_dark() else YELLOW_DEEP) if score >= 60 else RED


def _v(*stops: str) -> str:
    """Vertical gradient from evenly listed 'position colour' stops."""
    return "qlineargradient(x1:0, y1:0, x2:0, y2:1, " + ", ".join(f"stop:{s}" for s in stops) + ")"


GLOSS_YELLOW = _v("0 #fff6c4", "0.48 #ffdc4a", "0.52 #ffc91f", "1 #eba900")
GLOSS_YELLOW_HOVER = _v("0 #fffbe0", "0.48 #ffe566", "0.52 #ffd23d", "1 #f5b400")
GLOSS_BLACK = _v("0 #5a5a5a", "0.48 #333333", "0.52 #1c1c1c", "1 #050505")
PRESSED_YELLOW = _v("0 #c98f00", "0.2 #eaa900", "1 #ffcf33")


def stylesheet() -> str:
    c = PALETTES[MODE]
    gloss = _v(f"0 {c['BTN_1']}", f"0.48 {c['BTN_2']}", f"0.52 {c['BTN_3']}", f"1 {c['BTN_4']}")
    gloss_hover = _v(f"0 {c['BTN_1']}", f"0.48 {c['BTN_1']}", f"0.52 {c['BTN_2']}", f"1 {c['BTN_3']}")
    pressed = _v(f"0 {c['BTN_4']}", f"0.2 {c['BTN_3']}", f"1 {c['BTN_2']}")
    inset = _v(f"0 {c['FIELD_TOP']}", f"0.14 {c['FIELD']}", f"1 {c['FIELD']}")
    card = _v(f"0 {c['CARD_TOP']}", f"1 {c['CARD_BOTTOM']}")
    return f"""
* {{ font-family: "Segoe UI", "Inter", Arial, sans-serif; font-size: 10pt; color: {c['TEXT']}; }}
QMainWindow, QWidget#page {{ background: {c['PAPER']}; }}

/* ---- black lacquer sidebar (same in both modes) ---- */
QWidget#sidebar {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2b2b2b, stop:0.06 #1a1a1a,
                   stop:0.94 #0e0e0e, stop:1 #000000); border-right: 3px solid {YELLOW}; }}
QWidget#sidebar QLabel {{ color: #f4f4f4; background: transparent; }}
QWidget#sidebar QLabel#brand {{ font-size: 16pt; font-weight: 800; letter-spacing: 1px; color: {YELLOW}; }}
QWidget#sidebar QLabel#tagline {{ color: #d9d2b8; font-size: 9pt; }}
QWidget#sidebar QLabel#navSection {{ color: #8f8873; font-size: 8pt; font-weight: 700; letter-spacing: 2px;
                                     padding: 8px 0 2px 10px; }}
QWidget#sidebar QLabel#catSays {{ color: {YELLOW_LIGHT}; font-size: 9.5pt; font-weight: 600; }}
QWidget#sidebar QPushButton#segL, QWidget#sidebar QPushButton#segR {{ background: {GLOSS_BLACK}; color: #d6d0bd;
    border: 1px solid #4a4a4a; border-bottom: 3px solid #000; padding: 5px 8px; font-weight: 600; border-radius: 0; }}
QWidget#sidebar QPushButton#segL {{ border-top-left-radius: 14px; border-bottom-left-radius: 14px; border-right: none; }}
QWidget#sidebar QPushButton#segR {{ border-top-right-radius: 14px; border-bottom-right-radius: 14px; }}
QWidget#sidebar QPushButton#segL:hover, QWidget#sidebar QPushButton#segR:hover {{ color: #ffffff; }}
QWidget#sidebar QPushButton#segL:checked, QWidget#sidebar QPushButton#segR:checked {{ background: {GLOSS_YELLOW};
    color: #000000; border: 1px solid #000; border-bottom: 3px solid #6e5200; font-weight: 700; }}

QLabel#muted {{ color: {c['MUTED']}; font-size: 9pt; }}
QLabel#pageTitle {{ font-size: 18pt; font-weight: 700; }}
QLabel#pageSubtitle {{ color: {c['MUTED']}; }}
QLabel#sectionTitle {{ font-size: 11pt; font-weight: 700; }}
QLabel#heroTitle {{ font-size: 16pt; font-weight: 800; }}
QLabel#kicker {{ color: {c['ACCENT']}; font-size: 8pt; font-weight: 800; letter-spacing: 2px; }}
QLabel#statValue {{ font-size: 22pt; font-weight: 800; }}
QLabel#statLabel {{ color: {c['MUTED']}; font-size: 9pt; }}
QLabel#chip {{ background: {c['FIELD']}; border: 1px solid {c['BORDER']}; border-radius: 10px; padding: 2px 10px;
              color: {c['MUTED']}; font-size: 8.5pt; font-weight: 600; }}
QLabel#stepNumber {{ background: {GLOSS_YELLOW}; color: #000; border: 1px solid {GOLD_EDGE}; border-bottom: 2px solid #6e5200;
                    border-radius: 15px; font-weight: 800; font-size: 11pt; min-width: 30px; max-width: 30px;
                    min-height: 28px; max-height: 28px; }}
QLabel#stepNumberDone {{ background: {GLOSS_BLACK}; color: {YELLOW}; border: 1px solid #000; border-bottom: 2px solid #000;
                        border-radius: 15px; font-weight: 800; font-size: 11pt; min-width: 30px; max-width: 30px;
                        min-height: 28px; max-height: 28px; }}

/* ---- bevelled cards ---- */
QFrame#card {{ background: {card}; border: 1px solid {c['BORDER']}; border-top: 1px solid {c['CARD_LIGHT']};
              border-bottom: 3px solid {c['CARD_EDGE']}; border-radius: 10px; }}
QFrame#card QLabel, QFrame#card QCheckBox {{ background: transparent; }}
QFrame#heroCard {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #2a2a2a, stop:0.55 #111111, stop:1 #000000);
                  border: 1px solid #000; border-bottom: 4px solid {YELLOW_DEEP}; border-radius: 12px; }}
QFrame#heroCard QLabel {{ color: #f4f1e6; background: transparent; }}
QFrame#heroCard QLabel#muted {{ color: #bdb59b; }}
QFrame#heroCard QLabel#kicker {{ color: {YELLOW}; }}
QFrame#heroCard QLabel#chip {{ background: #262626; border: 1px solid #4a4a4a; color: #e8e1c6; }}
QFrame#paperDesk {{ background: {c['DESK']}; border: 1px solid {c['BORDER']}; border-top: 2px solid {c['CARD_EDGE']};
                   border-radius: 10px; }}
QFrame#banner {{ background: {_v(f"0 {c['BANNER_TOP']}", f"1 {c['BANNER_BOTTOM']}")}; border: 1px solid {c['BANNER_EDGE']};
                border-bottom: 3px solid #a98700; border-radius: 6px; }}
QFrame#banner QLabel {{ color: {c['BANNER_TEXT']}; background: transparent; }}
QFrame#warnBanner {{ background: {GLOSS_BLACK}; border: 2px solid {YELLOW}; border-radius: 6px; }}
QFrame#warnBanner QLabel {{ color: {YELLOW_LIGHT}; font-weight: 600; background: transparent; }}

/* ---- glossy raised buttons ---- */
QPushButton {{ background: {gloss}; border: 1px solid {c['BTN_EDGE']}; border-bottom: 3px solid {c['BTN_SHADOW']};
              border-radius: 8px; padding: 6px 16px; font-weight: 600; color: {c['BTN_TEXT']}; }}
QPushButton:hover {{ background: {gloss_hover}; border-color: {YELLOW_DEEP}; }}
QPushButton:pressed {{ background: {pressed}; border-bottom: 1px solid {c['BTN_SHADOW']}; padding-top: 8px; }}
QPushButton:disabled {{ background: {c['BTN_DISABLED']}; color: {c['BTN_DISABLED_TEXT']}; border: 1px solid {c['BORDER']};
                       border-bottom: 3px solid {c['BORDER']}; }}
QPushButton:checked {{ background: {pressed}; border: 1px solid {YELLOW_DEEP}; border-bottom: 1px solid {YELLOW_DEEP}; }}
QPushButton#primary {{ background: {GLOSS_YELLOW}; border: 1px solid {GOLD_EDGE}; border-bottom: 3px solid #6e5200;
                      color: #000000; font-weight: 700; }}
QPushButton#primary:hover {{ background: {GLOSS_YELLOW_HOVER}; }}
QPushButton#primary:pressed {{ background: {PRESSED_YELLOW}; border-bottom: 1px solid #6e5200; padding-top: 8px; }}
QPushButton#primary:disabled {{ background: {'#4a4328' if MODE == 'dark' else '#efe6bd'}; color: {'#8d8360' if MODE == 'dark' else '#a59b6f'};
                               border: 1px solid {'#5d5432' if MODE == 'dark' else '#cfc48f'}; border-bottom: 3px solid {'#5d5432' if MODE == 'dark' else '#cfc48f'}; }}
QPushButton#danger {{ background: {GLOSS_BLACK}; border: 1px solid #000000; border-bottom: 3px solid #000000; color: {YELLOW}; }}
QPushButton#danger:hover {{ color: #ffffff; border-color: {YELLOW_DEEP}; }}
QPushButton#danger:pressed {{ background: #000000; border-bottom: 1px solid #000; padding-top: 8px; }}
QPushButton#danger:disabled {{ background: #3d3d3d; color: #8d8d8d; border-color: #3d3d3d; }}
QPushButton#nav {{ background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 7px 10px;
                  text-align: left; color: #dcdcdc; font-size: 10.5pt; font-weight: 500; }}
QPushButton#nav:hover {{ background: {_v("0 #3d3d3d", "1 #222222")}; border: 1px solid #4a4a4a; color: #ffffff; }}
QPushButton#nav:checked {{ background: {GLOSS_YELLOW}; border: 1px solid #000000; border-bottom: 3px solid #6e5200;
                          color: #000000; font-weight: 700; }}
QPushButton#seg {{ border-radius: 0; padding: 5px 12px; margin: 0; }}
QPushButton#seg:checked {{ background: {GLOSS_YELLOW}; color: #000; border: 1px solid {GOLD_EDGE}; }}

/* ---- inset fields ---- */
QLineEdit, QSpinBox, QComboBox, QTextBrowser, QTextEdit {{
    background: {inset}; border: 1px solid {c['FIELD_EDGE']}; border-top: 2px solid {c['FIELD_EDGE_TOP']}; border-radius: 6px;
    padding: 5px 8px; color: {c['TEXT']}; selection-background-color: {YELLOW}; selection-color: #000000; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border: 2px solid {YELLOW_DEEP}; }}
QComboBox QAbstractItemView {{ background: {c['FIELD']}; border: 1px solid {c['FIELD_EDGE_TOP']};
                              selection-background-color: {YELLOW}; selection-color: #000000; }}
QPlainTextEdit#log {{ background: #0c0c0c; color: #ffd95a; border: 2px solid #000000; border-top: 3px solid #000000;
                     border-radius: 6px; padding: 6px 8px; font-family: Consolas, "Cascadia Mono", monospace; font-size: 9pt;
                     selection-background-color: {YELLOW}; selection-color: #000; }}
QCheckBox {{ spacing: 9px; font-weight: 600; }}
QCheckBox::indicator {{ width: 17px; height: 17px; border: 1px solid {c['FIELD_EDGE']}; border-top: 2px solid {c['FIELD_EDGE_TOP']};
                       border-radius: 4px; background: {inset}; }}
QCheckBox::indicator:hover {{ border-color: {YELLOW_DEEP}; }}
QCheckBox::indicator:checked {{ background: {GLOSS_YELLOW}; border: 1px solid {GOLD_EDGE}; image: url("{asset('check.png')}"); }}
QCheckBox::indicator:disabled {{ background: {c['BTN_DISABLED']}; border-color: {c['BORDER']}; }}

/* ---- progress: black groove, yellow fill ---- */
QProgressBar {{ background: {_v("0 #000000", "1 #333333")}; border: 1px solid #000000; border-radius: 8px; min-height: 16px;
               max-height: 16px; text-align: center; font-size: 8pt; font-weight: 700; color: #ffffff; }}
QProgressBar::chunk {{ background: {GLOSS_YELLOW}; border-radius: 7px; }}

/* ---- tables ---- */
QTableWidget, QTreeWidget, QListWidget {{ background: {c['FIELD']}; alternate-background-color: {c['TABLE_ALT']};
    border: 1px solid {c['FIELD_EDGE']}; border-top: 2px solid {c['FIELD_EDGE_TOP']}; border-radius: 6px;
    gridline-color: {c['GRID']}; outline: none; color: {c['TEXT']}; }}
QTableWidget::item, QTreeWidget::item, QListWidget::item {{ padding: 5px 6px; border: none; }}
QTableWidget::item:selected, QTreeWidget::item:selected, QListWidget::item:selected {{ background: #ffe27a; color: #000000; }}
QListWidget#outline {{ background: transparent; border: none; }}
QListWidget#outline::item {{ padding: 6px 8px; border-radius: 6px; }}
QListWidget#outline::item:hover {{ background: {c['TABLE_ALT']}; }}
QHeaderView::section {{ background: {GLOSS_BLACK}; color: {YELLOW}; border: none; border-right: 1px solid #3a3a3a;
                        padding: 6px 8px; font-weight: 700; }}
QTableCornerButton::section {{ background: #111111; border: none; }}

/* ---- folder tabs ---- */
QTabBar {{ font-weight: 700; }}
QTabWidget::pane {{ border: none; border-top: 2px solid {'#000000' if MODE == 'light' else YELLOW_DEEP}; }}
QTabBar::tab {{ background: {gloss}; color: {c['BTN_TEXT']}; border: 1px solid {c['BTN_EDGE']}; border-bottom: none;
               border-top-left-radius: 8px; border-top-right-radius: 8px; padding: 8px 18px; margin-right: 3px; font-weight: 700; }}
QTabBar::tab:hover {{ background: {gloss_hover}; }}
QTabBar::tab:selected {{ background: {GLOSS_YELLOW}; color: #000000; border: 1px solid #000000; border-bottom: none; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: {c['TRACK']}; width: 13px; margin: 0; border-left: 1px solid {c['TRACK_EDGE']}; }}
QScrollBar::handle:vertical {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6a6a6a, stop:0.5 #3a3a3a, stop:1 #1a1a1a);
                              border: 1px solid #000; border-radius: 5px; min-height: 30px; margin: 1px; }}
QScrollBar::handle:vertical:hover {{ background: {YELLOW_DEEP}; }}
QScrollBar:horizontal {{ background: {c['TRACK']}; height: 13px; margin: 0; border-top: 1px solid {c['TRACK_EDGE']}; }}
QScrollBar::handle:horizontal {{ background: {_v("0 #6a6a6a", "0.5 #3a3a3a", "1 #1a1a1a")}; border: 1px solid #000;
                                border-radius: 5px; min-width: 30px; margin: 1px; }}
QScrollBar::handle:horizontal:hover {{ background: {YELLOW_DEEP}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: {c['PAPER']}; }}
QToolTip {{ background: #fff6c2; color: #000000; border: 1px solid #000000; padding: 5px; }}
QMessageBox, QDialog {{ background: {c['PAPER']}; }}
QStatusBar {{ background: {_v("0 #2c2c2c", "1 #0a0a0a")}; border-top: 2px solid {YELLOW}; }}
QStatusBar, QStatusBar QLabel {{ color: #e8e2c8; font-size: 9pt; }}
QStatusBar::item {{ border: none; }}
"""


set_mode("light")
STYLESHEET = stylesheet()  # kept for backwards compatibility
