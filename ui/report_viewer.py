"""F. Report Viewer - preview in memory; write a file only where the user explicitly chooses."""
from __future__ import annotations

import re
from pathlib import Path

from PyQt5.QtWidgets import QFileDialog, QHBoxLayout, QMessageBox, QPushButton, QTextBrowser

from reporting.html_report import render_html
from reporting.json_report import render_json
from reporting.pdf_report import write_pdf
from ui.widgets import Page, banner, label


class ReportViewerPage(Page):
    def __init__(self, main) -> None:
        super().__init__("Report Viewer", "", scroll=False)
        self.main = main
        bar = QHBoxLayout()
        bar.addWidget(label("Reports are never saved automatically. Export writes one file to the location you pick.",
                            "muted", wrap=True), 1)
        self.buttons = []
        for text, kind, primary in (("Export PDF...", "pdf", True), ("Export HTML...", "html", False), ("Export JSON...", "json", False)):
            btn = QPushButton(text)
            if primary:
                btn.setObjectName("primary")
            btn.clicked.connect(lambda _=False, k=kind: self._export(k))
            self.buttons.append(btn)
            bar.addWidget(btn)
        self.body.addLayout(bar)
        self.empty = banner("No report yet. Run an assessment to generate one.")
        self.body.addWidget(self.empty)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(False)
        self.view.setStyleSheet("QTextBrowser { background: #ffffff; color: #1f2937; border-radius: 8px; padding: 14px; }")
        self.body.addWidget(self.view, 1)
        self._rendered_for = None
        self.refresh()

    def refresh(self) -> None:
        a = self.main.assessment
        self.view.setVisible(a is not None)
        self.empty.setVisible(a is None)
        for b in self.buttons:
            b.setEnabled(a is not None)
        if a is None:
            self.view.clear()
            self._rendered_for = None
        elif self._rendered_for is not a:
            self.view.setHtml(render_html(a))
            self._rendered_for = a

    def _export(self, kind: str) -> None:
        a = self.main.assessment
        if a is None:
            return
        safe = re.sub(r"[^\w\-]+", "_", a.project_name).strip("_") or "project"
        default = str(Path.home() / f"COOPER_QA_{safe}_{a.started:%Y%m%d_%H%M}.{kind}")
        filters = {"pdf": "PDF document (*.pdf)", "html": "HTML document (*.html)", "json": "JSON file (*.json)"}
        path, _ = QFileDialog.getSaveFileName(self, f"Export {kind.upper()} report", default, filters[kind])
        if not path:
            return
        if not path.lower().endswith("." + kind):
            path += "." + kind
        try:
            if kind == "pdf":
                write_pdf(a, path)
            else:
                Path(path).write_text(render_html(a) if kind == "html" else render_json(a), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001 - shown to the user
            QMessageBox.critical(self, "Export failed", f"The report could not be written:\n{exc}")
            return
        self.main.statusBar().showMessage(f"Report exported to {path}", 8000)
        QMessageBox.information(self, "Report exported", f"Saved to:\n{path}")
