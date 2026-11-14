"""PDF report, rendered from the HTML report with Qt's own print engine (no extra dependency)."""
from __future__ import annotations

from PyQt5.QtCore import QMarginsF, QSizeF
from PyQt5.QtGui import QFont, QPageLayout, QPageSize, QTextDocument
from PyQt5.QtPrintSupport import QPrinter

from core.models import Assessment
from reporting.html_report import render_html


def write_pdf(a: Assessment, path: str) -> None:
    """Must be called from the GUI thread. ``path`` is always a location the user picked."""
    printer = QPrinter(QPrinter.ScreenResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(path)
    printer.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(14, 14, 14, 14),
                                      QPageLayout.Millimeter))
    doc = QTextDocument()
    doc.setDefaultFont(QFont("Segoe UI", 9))
    doc.setHtml(render_html(a))
    doc.setPageSize(QSizeF(printer.pageRect(QPrinter.DevicePixel).size()))
    doc.print_(printer)
