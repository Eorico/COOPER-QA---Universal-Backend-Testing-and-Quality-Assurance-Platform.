"""F. Report Viewer - preview in memory; write a file only where the user explicitly chooses."""
from __future__ import annotations

import re
from html import unescape
from pathlib import Path

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                             QTextBrowser, QVBoxLayout)

from core.result_normalizer import grade
from reporting.html_report import render_html
from reporting.json_report import render_json
from reporting.pdf_report import write_pdf
from ui import icons, theme
from ui.widgets import Page, ScoreRing, banner, card, chip, drop_shadow, label, on_theme, section_title, set_icon

SECTION = re.compile(r'<a name="(s\d+)"></a>.*?font-weight:bold; color:#121212;">(.*?)</span>', re.S)
SECTION_ICONS = {"Project": "folder", "Overall result": "gauge", "Summary": "chart", "Module details": "flow",
                 "Failed checks": "x", "Failure diagnosis": "search", "Recommendations": "check",
                 "Testing limitations": "info"}


class ReportViewerPage(Page):
    def __init__(self, main) -> None:
        super().__init__("Report Viewer", "", scroll=False)
        self.main = main
        self._rendered_for = None
        self.zoom = 0

        bar, bl = card(QHBoxLayout, margins=14, spacing=10)
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        self.title = label("Assessment report", "sectionTitle")
        title_box.addWidget(self.title)
        title_box.addWidget(label("Never saved automatically. Export writes one file to the place you pick.", "muted", wrap=True))
        bl.addLayout(title_box, 1)
        self.zoom_out = set_icon(QPushButton(), "zoom_out")
        self.zoom_out.setToolTip("Smaller text")
        self.zoom_out.clicked.connect(lambda: self._zoom(-1))
        self.zoom_in = set_icon(QPushButton(), "zoom_in")
        self.zoom_in.setToolTip("Larger text")
        self.zoom_in.clicked.connect(lambda: self._zoom(1))
        bl.addWidget(self.zoom_out)
        bl.addWidget(self.zoom_in)
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        bl.addWidget(sep)
        self.buttons = []
        for text, kind, icon_name, primary in (("Export PDF", "pdf", "pdf", True), ("HTML", "html", "html", False),
                                               ("JSON", "json", "json", False)):
            btn = QPushButton(text)
            if primary:
                btn.setObjectName("primary")
            set_icon(btn, icon_name)
            btn.setToolTip(f"Save the report as {kind.upper()} to a location you choose")
            btn.clicked.connect(lambda _=False, k=kind: self._export(k))
            self.buttons.append(btn)
            bl.addWidget(btn)
        self.body.addWidget(bar)

        self.empty = banner("No report yet. Run an assessment to generate one.")
        self.body.addWidget(self.empty)

        self.content = QHBoxLayout()
        self.content.setSpacing(14)
        side, sl = card(spacing=10)
        side.setFixedWidth(250)
        self.ring = ScoreRing(120)
        sl.addWidget(self.ring, 0, Qt.AlignHCenter)
        self.project = label("", "sectionTitle", wrap=True)
        self.project.setAlignment(Qt.AlignHCenter)
        sl.addWidget(self.project)
        self.meta = chip("")
        sl.addWidget(self.meta, 0, Qt.AlignHCenter)
        sl.addSpacing(6)
        sl.addLayout(section_title("Contents", "document"))
        self.outline = QListWidget()
        self.outline.setObjectName("outline")
        self.outline.setIconSize(QSize(16, 16))
        self.outline.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.outline.setTextElideMode(Qt.ElideRight)
        self.outline.itemClicked.connect(lambda item: self.view.scrollToAnchor(item.data(Qt.UserRole)))
        sl.addWidget(self.outline, 1)
        self.side = side
        self.content.addWidget(side)

        desk, dl = card(margins=22, name="paperDesk")
        self.desk = desk
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(False)
        self.view.setObjectName("paper")
        self.view.setStyleSheet("QTextBrowser#paper { background: #ffffff; color: #1f1f1f; border: 1px solid #c9c3b0; "
                                "border-radius: 2px; padding: 26px 34px; }")
        self.view.setMaximumWidth(920)
        drop_shadow(self.view, 26, 6, 90)
        paper_row = QHBoxLayout()
        paper_row.addStretch(1)
        paper_row.addWidget(self.view, 100)
        paper_row.addStretch(1)
        dl.addLayout(paper_row, 1)
        self.content.addWidget(desk, 1)
        self.body.addLayout(self.content, 1)
        on_theme(self, self._sync_outline_icons)
        self.refresh()

    def _zoom(self, step: int) -> None:
        if -3 <= self.zoom + step <= 6:
            self.zoom += step
            (self.view.zoomIn if step > 0 else self.view.zoomOut)(1)

    def _sync_outline_icons(self) -> None:
        for i in range(self.outline.count()):
            item = self.outline.item(i)
            item.setIcon(icons.icon(SECTION_ICONS.get(item.text(), "document"), theme.ACCENT, size=16))

    def refresh(self) -> None:
        a = self.main.assessment
        has = a is not None
        self.side.setVisible(has)
        self.desk.setVisible(has)
        self.empty.setVisible(not has)
        for b in self.buttons + [self.zoom_in, self.zoom_out]:
            b.setEnabled(has)
        if a is None:
            self.view.clear()
            self.outline.clear()
            self._rendered_for = None
            self.title.setText("Assessment report")
            return
        if self._rendered_for is a:
            return
        html = render_html(a)
        self.view.setHtml(html)
        self._rendered_for = a
        self.title.setText(f"Assessment report · {a.project_name}")
        self.ring.set(a.overall_score, f"Grade {grade(a.overall_score)}")
        self.project.setText(a.project_name)
        self.meta.setText(f"{a.framework} · {a.started:%d %b %Y}")
        self.outline.clear()
        for anchor, title in SECTION.findall(html):
            item = QListWidgetItem(unescape(re.sub(r"<[^>]+>", "", title)))
            item.setData(Qt.UserRole, anchor)
            self.outline.addItem(item)
        self._sync_outline_icons()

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
