"""E. Results Dashboard - scores, findings by severity, checks, explanations and suggested fixes."""
from __future__ import annotations

from html import escape

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (QComboBox, QHBoxLayout, QHeaderView, QLineEdit, QPushButton, QSplitter, QTableWidget,
                             QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from core.models import CATEGORIES, SEVERITY_ORDER, Status
from core.result_normalizer import grade
from ui import theme
from ui.widgets import Page, ScoreRing, banner, card, cell, colored, label


def _table(headers: list[str], stretch: int) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().hide()
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setSelectionMode(QTableWidget.SingleSelection)
    t.setAlternatingRowColors(True)
    t.setWordWrap(False)
    t.verticalHeader().setDefaultSectionSize(29)
    for i in range(len(headers)):
        t.horizontalHeader().setSectionResizeMode(i, QHeaderView.Stretch if i == stretch else QHeaderView.ResizeToContents)
    return t


class ResultsDashboardPage(Page):
    def __init__(self, main) -> None:
        super().__init__("Results Dashboard", "", scroll=False)
        self.main = main
        self.empty = banner("No results yet. Run an assessment from Testing Configuration.")
        self.body.addWidget(self.empty)
        self.tabs = QTabWidget()
        self.body.addWidget(self.tabs, 1)
        self._build_overview()
        self._build_findings()
        self._build_checks()
        self._build_measurements()
        self.refresh()

    # ------------------------------------------------------------------ overview
    def _build_overview(self) -> None:
        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(12)
        score_card, sl = card()
        self.ring = ScoreRing(160)
        sl.addWidget(self.ring, 0, Qt.AlignHCenter)
        self.headline = label("", wrap=True)
        self.headline.setAlignment(Qt.AlignHCenter)
        sl.addWidget(self.headline)
        report_btn = QPushButton("Open report")
        report_btn.setObjectName("primary")
        report_btn.clicked.connect(lambda: self.main.go("report"))
        sl.addWidget(report_btn)
        sl.addStretch(1)
        top.addWidget(score_card, 1)
        sev_card, vl = card()
        vl.addWidget(label("Findings by severity", "sectionTitle"))
        self.sev_labels = {}
        for sev in SEVERITY_ORDER:
            row = QHBoxLayout()
            name = label(sev.value)
            name.setStyleSheet(f"color: {theme.SEVERITY_COLOR[sev]}; font-weight: 600;")
            value = label("0", "sectionTitle")
            row.addWidget(name)
            row.addStretch(1)
            row.addWidget(value)
            self.sev_labels[sev] = value
            vl.addLayout(row)
        vl.addWidget(label("Checks", "sectionTitle"))
        self.check_summary = label("", "muted", wrap=True)
        vl.addWidget(self.check_summary)
        vl.addStretch(1)
        top.addWidget(sev_card, 1)
        cat_card, cl = card()
        cl.addWidget(label("Assessment scores by category", "sectionTitle"))
        self.categories = _table(["Category", "Result", "Score", "Grade"], 0)
        self.categories.setSelectionMode(QTableWidget.NoSelection)
        cl.addWidget(self.categories)
        top.addWidget(cat_card, 3)
        layout.addLayout(top, 4)
        mod_card, ml = card()
        ml.addWidget(label("Modules", "sectionTitle"))
        self.modules = _table(["Module", "Result", "Score", "Passed", "Failed", "Findings", "Time", "Outcome"], 7)
        self.modules.setSelectionMode(QTableWidget.NoSelection)
        ml.addWidget(self.modules)
        layout.addWidget(mod_card, 5)
        self.tabs.addTab(host, "Overview")

    # ------------------------------------------------------------------ findings
    def _build_findings(self) -> None:
        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 12, 0, 0)
        filters = QHBoxLayout()
        self.sev_filter = QComboBox()
        self.sev_filter.addItems(["All severities"] + [s.value for s in SEVERITY_ORDER])
        self.mod_filter = QComboBox()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by text, file or rule...")
        self.search.setClearButtonEnabled(True)
        self.count = label("", "muted")
        for w in (self.sev_filter, self.mod_filter):
            filters.addWidget(w)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.count)
        layout.addLayout(filters)
        split = QSplitter(Qt.Vertical)
        self.findings = _table(["Severity", "Module", "Finding", "Location"], 2)
        split.addWidget(self.findings)
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(False)
        self.detail.setPlaceholderText("Select a finding to see the explanation and the suggested fix.")
        split.addWidget(self.detail)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        layout.addWidget(split, 1)
        self.sev_filter.currentIndexChanged.connect(lambda _: self._fill_findings())
        self.mod_filter.currentIndexChanged.connect(lambda _: self._fill_findings())
        self.search.textChanged.connect(lambda _: self._fill_findings())
        self.findings.itemSelectionChanged.connect(self._show_finding)
        self.tabs.addTab(host, "Findings")

    # ------------------------------------------------------------------ checks
    def _build_checks(self) -> None:
        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 12, 0, 0)
        filters = QHBoxLayout()
        self.status_filter = QComboBox()
        self.status_filter.addItems(["All results", "Failed and warnings"] + [s.value for s in Status])
        self.check_count = label("", "muted")
        filters.addWidget(self.status_filter)
        filters.addStretch(1)
        filters.addWidget(self.check_count)
        layout.addLayout(filters)
        self.checks = _table(["Result", "Module", "Check", "Detail", "Time"], 3)
        layout.addWidget(self.checks, 1)
        self.status_filter.currentIndexChanged.connect(lambda _: self._fill_checks())
        self.tabs.addTab(host, "Passed and failed checks")

    def _build_measurements(self) -> None:
        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 12, 0, 0)
        self.measurements = _table(["Module", "Measurement", "Value"], 1)
        self.measurements.setSelectionMode(QTableWidget.NoSelection)
        layout.addWidget(self.measurements, 3)
        layout.addWidget(label("Testing limitations", "sectionTitle"))
        self.limits = QTextBrowser()
        layout.addWidget(self.limits, 2)
        self.tabs.addTab(host, "Measurements and limitations")

    # ------------------------------------------------------------------ data
    def refresh(self) -> None:
        a = self.main.assessment
        self.tabs.setVisible(a is not None)
        self.empty.setVisible(a is None)
        if a is None:
            return
        self.ring.set(a.overall_score, f"Grade {grade(a.overall_score)}")
        duration = (a.finished - a.started).total_seconds() if a.finished else 0
        self.headline.setText(f"<b>{escape(a.project_name)}</b><br><span style='color:{theme.MUTED};'>"
                              f"{escape(a.framework)} · {duration:.0f}s"
                              + (" · cancelled" if a.cancelled else "") + "</span>")
        sev = a.severity_counts()
        for s, widget in self.sev_labels.items():
            widget.setText(str(sev[s]))
        tests = a.test_counts()
        self.check_summary.setText(f"{tests[Status.PASSED]} passed · {tests[Status.FAILED]} failed · "
                                   f"{tests[Status.WARNING]} warnings · {tests[Status.NOT_TESTED]} not tested · "
                                   f"{tests[Status.INCONCLUSIVE]} inconclusive")
        self.categories.setRowCount(len(CATEGORIES))
        for i, c in enumerate(CATEGORIES):
            status = a.category_status.get(c, Status.NOT_TESTED)
            score = a.category_scores.get(c)
            self.categories.setItem(i, 0, cell(c))
            self.categories.setItem(i, 1, colored(status.value, theme.STATUS_COLOR[status]))
            self.categories.setItem(i, 2, colored("–" if score is None else f"{score:.0f}", theme.score_color(score)))
            self.categories.setItem(i, 3, cell(grade(score)))
        self.modules.setRowCount(len(a.results))
        for i, r in enumerate(a.results):
            status = r.status or Status.INCONCLUSIVE
            self.modules.setItem(i, 0, cell(r.name))
            self.modules.setItem(i, 1, colored(status.value, theme.STATUS_COLOR[status]))
            self.modules.setItem(i, 2, colored("–" if r.score is None else f"{r.score:.0f}", theme.score_color(r.score)))
            self.modules.setItem(i, 3, cell(str(r.count(Status.PASSED))))
            self.modules.setItem(i, 4, cell(str(r.count(Status.FAILED))))
            self.modules.setItem(i, 5, cell(str(len(r.findings))))
            self.modules.setItem(i, 6, cell(f"{r.duration_s:.1f}s"))
            self.modules.setItem(i, 7, cell(r.summary, True))
        self.mod_filter.blockSignals(True)
        self.mod_filter.clear()
        self.mod_filter.addItems(["All modules"] + [r.name for r in a.results if r.findings])
        self.mod_filter.blockSignals(False)
        self._fill_findings()
        self._fill_checks()
        rows = [(r.name, str(k), str(v)) for r in a.results for k, v in r.metrics.items()]
        self.measurements.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                self.measurements.setItem(i, j, cell(text, j == 2))
        html = "".join(f"<p><b>{escape(r.name)}</b><br>" + "<br>".join("• " + escape(t) for t in r.limitations) + "</p>"
                       for r in a.results if r.limitations)
        self.limits.setHtml(html or "<p>No limitations were recorded.</p>")

    def _fill_findings(self) -> None:
        a = self.main.assessment
        if a is None:
            return
        sev = self.sev_filter.currentText()
        module = self.mod_filter.currentText()
        text = self.search.text().strip().lower()
        self.shown = []
        for r, f in a.all_findings():
            if sev != "All severities" and f.severity.value != sev:
                continue
            if module not in ("All modules", "") and r.name != module:
                continue
            if text and text not in f"{f.title} {f.file} {f.rule} {f.description} {f.evidence}".lower():
                continue
            self.shown.append((r, f))
        self.findings.setRowCount(len(self.shown))
        for i, (r, f) in enumerate(self.shown):
            self.findings.setItem(i, 0, colored(f.severity.value, theme.SEVERITY_COLOR[f.severity]))
            self.findings.setItem(i, 1, cell(r.name))
            self.findings.setItem(i, 2, cell(f.title, True))
            self.findings.setItem(i, 3, cell(f.location, True))
        total = sum(len(r.findings) for r in a.results)
        self.count.setText(f"{len(self.shown)} of {total} findings")
        self.detail.clear()
        if self.shown:
            self.findings.selectRow(0)
            self._show_finding()

    def _show_finding(self) -> None:
        row = self.findings.currentRow()
        if row < 0 or row >= len(getattr(self, "shown", [])):
            return
        r, f = self.shown[row]
        color = theme.SEVERITY_COLOR[f.severity]
        parts = [f"<h3 style='margin-bottom:4px;'>{escape(f.title)}</h3>",
                 f"<p><span style='color:{color}; font-weight:bold;'>{f.severity.value}</span>"
                 f" &nbsp;·&nbsp; {escape(r.name)}"
                 + (f" &nbsp;·&nbsp; <span style='color:{theme.MUTED};'>{escape(f.location)}</span>" if f.location else "") + "</p>"]
        if f.description:
            parts.append(f"<p><b>Explanation</b><br>{escape(f.description)}</p>")
        if f.evidence:
            parts.append(f"<p><b>Evidence</b><br><span style='font-family:Consolas,monospace; color:#2b2b2b;'>{escape(f.evidence)}</span></p>")
        if f.recommendation:
            parts.append(f"<p><b style='color:{theme.GREEN};'>Suggested fix</b><br>{escape(f.recommendation)}</p>")
        if f.rule:
            parts.append(f"<p style='color:{theme.MUTED};'>Rule: {escape(f.rule)}</p>")
        self.detail.setHtml("".join(parts))

    def _fill_checks(self) -> None:
        a = self.main.assessment
        if a is None:
            return
        choice = self.status_filter.currentText()
        order = [Status.FAILED, Status.WARNING, Status.INCONCLUSIVE, Status.NOT_TESTED, Status.PASSED]
        rows = [(r, t) for r in a.results for t in r.tests
                if choice == "All results" or (choice == "Failed and warnings" and t.status in (Status.FAILED, Status.WARNING))
                or t.status.value == choice]
        rows.sort(key=lambda rt: order.index(rt[1].status))
        self.checks.setRowCount(len(rows))
        for i, (r, t) in enumerate(rows):
            self.checks.setItem(i, 0, colored(t.status.value, theme.STATUS_COLOR[t.status]))
            self.checks.setItem(i, 1, cell(r.name))
            self.checks.setItem(i, 2, cell(t.name, True))
            self.checks.setItem(i, 3, cell(t.detail, True))
            time_item = cell(f"{t.duration_ms:.0f} ms" if t.duration_ms else "")
            time_item.setForeground(QColor(theme.MUTED))
            self.checks.setItem(i, 4, time_item)
        self.check_count.setText(f"{len(rows)} of {sum(len(r.tests) for r in a.results)} checks")
