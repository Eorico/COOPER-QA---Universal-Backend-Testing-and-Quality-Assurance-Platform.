"""COOPER QA - Universal Backend Testing and Quality Assurance Platform.

Standalone PyQt5 desktop application: no server, no database, no persistent state.
Run with:  python main.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

from PyQt5.QtCore import Qt  # noqa: E402
from PyQt5.QtGui import QIcon  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from ui.main_window import MainWindow  # noqa: E402
from ui.theme import STYLESHEET, asset  # noqa: E402
from utils.temporary_manager import sweep_stale  # noqa: E402


def main() -> int:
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
    app.setStyleSheet(STYLESHEET)
    sweep_stale()  # remove workspaces left behind by a session that crashed
    window = MainWindow()
    app.aboutToQuit.connect(window.cleanup.run)
    window.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
