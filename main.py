"""COOPER QA - Universal Backend Testing and Quality Assurance Platform.

Standalone PyQt5 desktop application: no server, no database, no persistent state.
Run with:  python main.py
"""
from __future__ import annotations

import utils.session
import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

from PyQt5.QtCore import Qt  # noqa: E402
from PyQt5.QtGui import QIcon  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from ui.main_window import MainWindow  # noqa: E402
from ui import theme  # noqa: E402
from ui.theme import asset  # noqa: E402
from utils.temporary_manager import sweep_stale  # noqa: E402


def _report_error(kind, value, tb) -> None:
    """A bug in drawing code must not close the app (PyQt aborts by default). Printed only, never stored."""
    if sys.stderr is not None:  # a windowed .exe has no console
        traceback.print_exception(kind, value, tb)


def main() -> int:
    sys.excepthook = _report_error
    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    if sys.platform == "win32":  # make the taskbar show Cooper's icon instead of the Python one
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CooperQA.Desktop")
        except Exception:  # noqa: BLE001 - cosmetic only
            pass
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(asset("icon.ico")))
    app.setApplicationName("COOPER QA")
    app.setStyle("Fusion")
    theme.apply(app, "dark" if theme.system_prefers_dark() else "light")  # follows Windows; not saved
    sweep_stale()  # remove workspaces left behind by a session that crashed
    window = MainWindow()
    app.aboutToQuit.connect(window.cleanup.run)
    window.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
