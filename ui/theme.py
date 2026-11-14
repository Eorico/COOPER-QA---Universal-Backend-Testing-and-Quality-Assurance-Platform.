"""Colours and the application stylesheet.

Skeuomorphic look in yellow, white and black: glossy raised buttons, inset fields, bevelled
paper cards and a black lacquer sidebar. Green / red / amber appear only as result signals.
"""
from __future__ import annotations

from pathlib import Path

from core.models import Severity, Status

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def asset(name: str) -> str:
    return (ASSETS / name).as_posix()


# Palette
YELLOW = "#ffc91f"
YELLOW_LIGHT = "#fff1a8"
YELLOW_DEEP = "#e9a800"
GOLD_EDGE = "#8f6b00"
BLACK = "#121212"
WHITE = "#ffffff"
PAPER = "#f3f1ea"

# Names used across the UI code
BG = PAPER
PANEL = WHITE
BORDER = "#b9b4a5"
TEXT = "#161616"
MUTED = "#5c574b"
ACCENT = "#9a6f00"      # dark gold: readable yellow-family text on white
GREEN = "#1d8a4b"
RED = "#c5282c"
AMBER = "#b36f00"
VIOLET = "#3b3b3b"
GREY = "#8a8578"

STATUS_COLOR = {Status.PASSED: GREEN, Status.FAILED: RED, Status.WARNING: AMBER,
                Status.NOT_TESTED: GREY, Status.INCONCLUSIVE: VIOLET}
SEVERITY_COLOR = {Severity.CRITICAL: "#8d0f1c", Severity.HIGH: RED, Severity.MEDIUM: AMBER,
                  Severity.LOW: ACCENT, Severity.INFO: GREY}


def score_color(score) -> str:
    if score is None:
        return GREY
    return GREEN if score >= 80 else YELLOW_DEEP if score >= 60 else RED


def _v(*stops: str) -> str:
    """Vertical gradient from evenly listed 'position colour' stops."""
    return "qlineargradient(x1:0, y1:0, x2:0, y2:1, " + ", ".join(f"stop:{s}" for s in stops) + ")"


GLOSS_GREY = _v("0 #ffffff", "0.48 #f1f1f1", "0.52 #e2e2e2", "1 #cfcfcf")
GLOSS_GREY_HOVER = _v("0 #ffffff", "0.48 #f8f8f8", "0.52 #ececec", "1 #dcdcdc")
GLOSS_YELLOW = _v("0 #fff6c4", "0.48 #ffdc4a", "0.52 #ffc91f", "1 #eba900")
GLOSS_YELLOW_HOVER = _v("0 #fffbe0", "0.48 #ffe566", "0.52 #ffd23d", "1 #f5b400")
GLOSS_BLACK = _v("0 #5a5a5a", "0.48 #333333", "0.52 #1c1c1c", "1 #050505")
PRESSED_GREY = _v("0 #bdbdbd", "0.2 #d3d3d3", "1 #e6e6e6")
PRESSED_YELLOW = _v("0 #c98f00", "0.2 #eaa900", "1 #ffcf33")
INSET = _v("0 #dedbd1", "0.14 #ffffff", "1 #ffffff")
CARD = _v("0 #ffffff", "1 #f4f2ea")

STYLESHEET = f"""
* {{ font-family: "Segoe UI", "Inter", Arial, sans-serif; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QWidget#page {{ background: {PAPER}; }}

/* ---- black lacquer sidebar ---- */
QWidget#sidebar {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2b2b2b, stop:0.06 #1a1a1a,
                   stop:0.94 #0e0e0e, stop:1 #000000); border-right: 3px solid {YELLOW}; }}
QWidget#sidebar QLabel {{ color: #f4f4f4; background: transparent; }}
QWidget#sidebar QLabel#brand {{ font-size: 16pt; font-weight: 800; letter-spacing: 1px; color: {YELLOW}; }}
QWidget#sidebar QLabel#tagline {{ color: #d9d2b8; font-size: 9pt; }}
QWidget#sidebar QLabel#catSays {{ color: {YELLOW_LIGHT}; font-size: 9.5pt; font-weight: 600; }}
QFrame#catStage {{ background: {_v("0 #fffdf2", "0.7 #fff0b0", "0.71 #d9a400", "0.78 #f6c21a", "1 #b98900")};
                  border: 2px solid #000000; border-top: 3px solid #000000; border-radius: 12px; }}
QFrame#catStage QLabel {{ background: transparent; }}

QLabel#muted {{ color: {MUTED}; font-size: 9pt; }}
QLabel#pageTitle {{ font-size: 18pt; font-weight: 700; }}
QLabel#pageSubtitle {{ color: {MUTED}; }}
QLabel#sectionTitle {{ font-size: 11pt; font-weight: 700; }}
QLabel#statValue {{ font-size: 22pt; font-weight: 800; }}
QLabel#statLabel {{ color: {MUTED}; font-size: 9pt; }}
QLabel#stepNumber {{ background: {GLOSS_YELLOW}; border: 1px solid {GOLD_EDGE}; border-bottom: 2px solid #6e5200;
                    border-radius: 15px; font-weight: 800; font-size: 11pt; min-width: 30px; max-width: 30px;
                    min-height: 28px; max-height: 28px; }}
QLabel#stepNumberDone {{ background: {GLOSS_BLACK}; color: {YELLOW}; border: 1px solid #000; border-bottom: 2px solid #000;
                        border-radius: 15px; font-weight: 800; font-size: 11pt; min-width: 30px; max-width: 30px;
                        min-height: 28px; max-height: 28px; }}

/* ---- bevelled paper cards ---- */
QFrame#card {{ background: {CARD}; border: 1px solid {BORDER}; border-top: 1px solid #dcd8cc;
              border-bottom: 3px solid #9d9785; border-radius: 10px; }}
QFrame#banner {{ background: {_v("0 #fff8cf", "1 #ffe680")}; border: 1px solid #c9a100;
                border-bottom: 3px solid #a98700; border-radius: 6px; }}
QFrame#warnBanner {{ background: {GLOSS_BLACK}; border: 2px solid {YELLOW}; border-radius: 6px; }}
QFrame#warnBanner QLabel {{ color: {YELLOW_LIGHT}; font-weight: 600; background: transparent; }}

/* ---- glossy raised buttons ---- */
QPushButton {{ background: {GLOSS_GREY}; border: 1px solid #8b8b8b; border-bottom: 3px solid #6b6b6b;
              border-radius: 8px; padding: 6px 16px; font-weight: 600; color: #141414; }}
QPushButton:hover {{ background: {GLOSS_GREY_HOVER}; border-color: #5e5e5e; }}
QPushButton:pressed {{ background: {PRESSED_GREY}; border-bottom: 1px solid #6b6b6b; padding-top: 8px; }}
QPushButton:disabled {{ background: #e7e5de; color: #a39f93; border: 1px solid #c6c2b6; border-bottom: 3px solid #c6c2b6; }}
QPushButton#primary {{ background: {GLOSS_YELLOW}; border: 1px solid {GOLD_EDGE}; border-bottom: 3px solid #6e5200;
                      color: #000000; font-weight: 700; }}
QPushButton#primary:hover {{ background: {GLOSS_YELLOW_HOVER}; }}
QPushButton#primary:pressed {{ background: {PRESSED_YELLOW}; border-bottom: 1px solid #6e5200; padding-top: 8px; }}
QPushButton#primary:disabled {{ background: #efe6bd; color: #a59b6f; border: 1px solid #cfc48f; border-bottom: 3px solid #cfc48f; }}
QPushButton#danger {{ background: {GLOSS_BLACK}; border: 1px solid #000000; border-bottom: 3px solid #000000; color: {YELLOW}; }}
QPushButton#danger:hover {{ color: #ffffff; }}
QPushButton#danger:pressed {{ background: #000000; border-bottom: 1px solid #000; padding-top: 8px; }}
QPushButton#danger:disabled {{ background: #6d6d6d; color: #bdbdbd; border-color: #6d6d6d; }}
QPushButton#nav {{ background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 9px 14px;
                  text-align: left; color: #dcdcdc; font-size: 10.5pt; font-weight: 500; }}
QPushButton#nav:hover {{ background: {_v("0 #3d3d3d", "1 #222222")}; border: 1px solid #4a4a4a; color: #ffffff; }}
QPushButton#nav:checked {{ background: {GLOSS_YELLOW}; border: 1px solid #000000; border-bottom: 3px solid #6e5200;
                          color: #000000; font-weight: 700; }}

/* ---- inset fields ---- */
QLineEdit, QSpinBox, QComboBox, QTextBrowser, QTextEdit {{
    background: {INSET}; border: 1px solid #9c978a; border-top: 2px solid #7c776b; border-radius: 6px;
    padding: 5px 8px; selection-background-color: {YELLOW}; selection-color: #000000; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border: 2px solid {YELLOW_DEEP}; }}
QComboBox QAbstractItemView {{ background: #ffffff; border: 1px solid #7c776b; selection-background-color: {YELLOW};
                              selection-color: #000000; }}
QPlainTextEdit#log {{ background: #0c0c0c; color: #ffd95a; border: 2px solid #000000; border-top: 3px solid #000000;
                     border-radius: 6px; padding: 6px 8px; font-family: Consolas, "Cascadia Mono", monospace; font-size: 9pt;
                     selection-background-color: {YELLOW}; selection-color: #000; }}
QCheckBox {{ spacing: 9px; font-weight: 600; }}
QCheckBox::indicator {{ width: 17px; height: 17px; border: 1px solid #7c776b; border-top: 2px solid #5f5b52;
                       border-radius: 4px; background: {INSET}; }}
QCheckBox::indicator:hover {{ border-color: {YELLOW_DEEP}; }}
QCheckBox::indicator:checked {{ background: {GLOSS_YELLOW}; border: 1px solid {GOLD_EDGE}; image: url("{asset('check.png')}"); }}
QCheckBox::indicator:disabled {{ background: #e7e5de; border-color: #c6c2b6; }}

/* ---- progress: black groove, yellow fill ---- */
QProgressBar {{ background: {_v("0 #000000", "1 #333333")}; border: 1px solid #000000; border-radius: 8px; min-height: 16px;
               max-height: 16px; text-align: center; font-size: 8pt; font-weight: 700; color: #ffffff; }}
QProgressBar::chunk {{ background: {GLOSS_YELLOW}; border-radius: 7px; }}

/* ---- tables ---- */
QTableWidget, QTreeWidget, QListWidget {{ background: #ffffff; alternate-background-color: #fbf7e4;
    border: 1px solid #9c978a; border-top: 2px solid #7c776b; border-radius: 6px; gridline-color: #e4e0d2; outline: none; }}
QTableWidget::item, QTreeWidget::item, QListWidget::item {{ padding: 5px 6px; border: none; }}
QTableWidget::item:selected, QTreeWidget::item:selected, QListWidget::item:selected {{ background: #ffe27a; color: #000000; }}
QHeaderView::section {{ background: {GLOSS_BLACK}; color: {YELLOW}; border: none; border-right: 1px solid #3a3a3a;
                        padding: 6px 8px; font-weight: 700; }}
QTableCornerButton::section {{ background: #111111; border: none; }}

/* ---- folder tabs ---- */
QTabBar {{ font-weight: 700; }}
QTabWidget::pane {{ border: none; border-top: 2px solid #000000; }}
QTabBar::tab {{ background: {GLOSS_GREY}; color: #333333; border: 1px solid #8b8b8b; border-bottom: none;
               border-top-left-radius: 8px; border-top-right-radius: 8px; padding: 8px 22px; margin-right: 3px; font-weight: 700; }}
QTabBar::tab:hover {{ background: {GLOSS_GREY_HOVER}; }}
QTabBar::tab:selected {{ background: {GLOSS_YELLOW}; color: #000000; border: 1px solid #000000; border-bottom: none; font-weight: 700; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: #dedbd1; width: 13px; margin: 0; border-left: 1px solid #c2bdb0; }}
QScrollBar::handle:vertical {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6a6a6a, stop:0.5 #3a3a3a, stop:1 #1a1a1a);
                              border: 1px solid #000; border-radius: 5px; min-height: 30px; margin: 1px; }}
QScrollBar::handle:vertical:hover {{ background: {YELLOW_DEEP}; }}
QScrollBar:horizontal {{ background: #dedbd1; height: 13px; margin: 0; border-top: 1px solid #c2bdb0; }}
QScrollBar::handle:horizontal {{ background: {_v("0 #6a6a6a", "0.5 #3a3a3a", "1 #1a1a1a")}; border: 1px solid #000;
                                border-radius: 5px; min-width: 30px; margin: 1px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: {PAPER}; }}
QToolTip {{ background: #fff6c2; color: #000000; border: 1px solid #000000; padding: 5px; }}
QMessageBox, QDialog {{ background: {PAPER}; }}
QStatusBar {{ background: {_v("0 #2c2c2c", "1 #0a0a0a")}; border-top: 2px solid {YELLOW}; }}
QStatusBar, QStatusBar QLabel {{ color: #e8e2c8; font-size: 9pt; }}
QStatusBar::item {{ border: none; }}
"""
