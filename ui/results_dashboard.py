"""E. Results Dashboard - score, findings by severity, category scores, checks, explanations and fixes."""
from __future__ import annotations

from html import escape

from PyQt5.QtCore import QRectF, QSize, Qt
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLineEdit, QPushButton,
                             QScrollArea, QSplitter, QStyle, QStyledItemDelegate, QTableWidget, QTabWidget,
                             QTextBrowser, QVBoxLayout, QWidget)

from core.models import CATEGORIES, SEVERITY_ORDER, Severity, Status
from core.diagnosis import as_html, diagnose
from core.result_normalizer import grade
from ui import icons, pixel, theme
from ui.widgets import (Donut, Meter, Page, ScoreRing, SeverityBars, banner, card, cell, chip, icon_label,
                        label, on_theme, paint_meter, pill_path, section_title, set_icon)

CATEGORY_ICONS = {"Security": "shield", "Vulnerabilities": "bug", "Unit Testing": "flask", "Functional Testing": "cog",
                  "API Reliability": "plug", "Authentication": "key", "Database Connectivity": "database",
                  "Layer Quality": "layers", "Performance": "gauge"}
SEVERITY_TONE = {Severity.CRITICAL: "CRITICAL", Severity.HIGH: "RED", Severity.MEDIUM: "AMBER", Severity.LOW: "ACCENT",
                 Severity.INFO: "GREY"}
STATUS_TONE = {Status.PASSED: "GREEN", Status.FAILED: "RED", Status.WARNING: "AMBER", Status.NOT_TESTED: "GREY",
               Status.INCONCLUSIVE: "VIOLET"}
PILL_ROLE = Qt.UserRole + 1     # theme tone name for the pill colour
SCORE_ROLE = Qt.UserRole + 2    # numeric score for the meter column


class PillDelegate(QStyledItemDelegate):
    """Paints the cell text as a rounded coloured pill (status or severity)."""

    def paint(self, p: QPainter, option, index) -> None:
        tone = index.data(PILL_ROLE)
        if not tone:
            return super().paint(p, option, index)
        self.initStyleOption(option, index)
        text = option.text
        option.text = ""
        option.widget.style().drawControl(QStyle.CE_ItemViewItem, option, p, option.widget)
        p.save()
        col = QColor(getattr(theme, tone, tone))
        p.setFont(pixel.font(14, bold=True))
        w = p.fontMetrics().horizontalAdvance(text) + 28
        r = QRectF(option.rect.left() + 6, option.rect.center().y() - 11, w, 22)
        fill = QColor(col)
        fill.setAlpha(55 if theme.is_dark() else 36)
        p.setPen(QPen(col, 2))
        p.setBrush(fill)
        p.drawPath(pill_path(r))
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawRect(QRectF(r.left() + 7, r.center().y() - 3, 6, 6))
        p.setPen(col)
        p.drawText(r.adjusted(18, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft, text)
        p.restore()

    def sizeHint(self, option, index) -> QSize:
        s = super().sizeHint(option, index)
        return QSize(s.width() + 44, max(s.height(), 30))


class MeterDelegate(QStyledItemDelegate):
    """Score as a number plus a small glossy meter."""

    def paint(self, p: QPainter, option, index) -> None:
        score = index.data(SCORE_ROLE)
        self.initStyleOption(option, index)
        option.text = ""
        option.widget.style().drawControl(QStyle.CE_ItemViewItem, option, p, option.widget)
        p.save()
        r = option.rect.adjusted(8, 0, -8, 0)
        p.setFont(pixel.font(15, bold=True))
        p.setPen(QColor(theme.score_color(score)))
        p.drawText(QRectF(r.left(), r.top(), 30, r.height()), Qt.AlignVCenter | Qt.AlignLeft,
                   "–" if score is None else f"{score:.0f}")
        paint_meter(p, QRectF(r.left() + 34, r.center().y() - 7, max(10, r.width() - 34), 14), score)
        p.restore()

    def sizeHint(self, option, index) -> QSize:
        return QSize(130, 30)


def _table(headers: list[str], stretch: int) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().hide()
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setSelectionMode(QTableWidget.SingleSelection)
    t.setAlternatingRowColors(True)
    t.setWordWrap(False)
    t.setShowGrid(False)
    t.verticalHeader().setDefaultSectionSize(34)
    for i in range(len(headers)):
        t.horizontalHeader().setSectionResizeMode(i, QHeaderView.Stretch if i == stretch else QHeaderView.ResizeToContents)
    return t


def pill_item(text: str, tone: str):
    item = cell(text)
    item.setData(PILL_ROLE, tone)
    return item


def score_item(score):
    item = cell("" if score is None else f"{score:.0f}")
    item.setData(SCORE_ROLE, score)
    return item


class CategoryTile(QFrame):
    def __init__(self, name: str) -> None:
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(icon_label(CATEGORY_ICONS.get(name, "cog"), "ACCENT", 18))
        title = label(name, "sectionTitle")
        title.setStyleSheet("font-size: 14pt;")
        head.addWidget(title, 1)
        self.grade = label("", "chip")
        head.addWidget(self.grade)
        lay.addLayout(head)
        row = QHBoxLayout()
        self.score = label("–", "statValue")
        self.score.setStyleSheet("font-size: 24pt;")
        row.addWidget(self.score)
        self.status = label("", "muted")
        row.addWidget(self.status, 1, Qt.AlignRight | Qt.AlignVCenter)
        lay.addLayout(row)
        self.meter = Meter(14)
        lay.addWidget(self.meter)
        self._data = (Status.NOT_TESTED, None)
        on_theme(self, self._paint)

    def set(self, status: Status, score) -> None:
        self._data = (status, score)
        self._paint()

    def _paint(self) -> None:
        status, score = self._data
        self.score.setText("–" if score is None else f"{score:.0f}")
        self.score.setStyleSheet(f"font-size: 24pt; color: {theme.score_color(score)};")
        self.status.setText(status.value)
        self.status.setStyleSheet(f"color: {theme.STATUS_COLOR[status]}; font-weight: 700;")
        self.grade.setText(f"Grade {grade(score)}")
        self.meter.set(score)


class ResultsDashboardPage(Page):
    def __init__(self, main) -> None:
        super().__init__("Results Dashboard", "", scroll=False)
        self.main = main
        self.empty = banner("No results yet. Run an assessment from Testing Configuration, then come back here.")
        self.body.addWidget(self.empty)
        self.tabs = QTabWidget()
        self.tabs.setIconSize(QSize(16, 16))
        self.body.addWidget(self.tabs, 1)
        self._build_overview()
        self._build_findings()
        self._build_checks()
        self._build_measurements()
        self._tab_icons()
        on_theme(self, self._tab_icons)
        self.refresh()

    @staticmethod
    def _fixed(table: QTableWidget, widths: dict) -> None:
        for col, width in widths.items():
            table.horizontalHeader().setSectionResizeMode(col, QHeaderView.Interactive)
            table.setColumnWidth(col, width)
        table.setTextElideMode(Qt.ElideRight)

    def _tab_icons(self) -> None:
        for i, name in enumerate(("dashboard", "bug", "check", "gauge")):
            self.tabs.setTabIcon(i, icons.icon(name, theme.BTN_TEXT, "#000000", 16))

    # ------------------------------------------------------------------ overview
    def _build_overview(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        host = QWidget()
        host.setObjectName("page")
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 14, 6, 6)
        layout.setSpacing(14)
        scroll.setWidget(host)

        hero, hl = card(QHBoxLayout, margins=20, spacing=22, name="heroCard")
        self.ring = ScoreRing(168)
        hl.addWidget(self.ring, 0, Qt.AlignVCenter)
        mid = QVBoxLayout()
        mid.setSpacing(6)
        mid.addWidget(label("ASSESSMENT RESULT", "kicker"))
        self.project_title = label("", "heroTitle")
        mid.addWidget(self.project_title)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(6)
        mid.addLayout(self.chips)
        self.verdict = label("", wrap=True)
        self.verdict.setStyleSheet("font-size: 15pt;")
        mid.addWidget(self.verdict)
        buttons = QHBoxLayout()
        report_btn = QPushButton("Open report")
        report_btn.setObjectName("primary")
        set_icon(report_btn, "document")
        report_btn.clicked.connect(lambda: self.main.go("report"))
        findings_btn = QPushButton("Review findings")
        findings_btn.setObjectName("danger")
        set_icon(findings_btn, "bug")
        findings_btn.clicked.connect(lambda: self.tabs.setCurrentIndex(1))
        buttons.addWidget(report_btn)
        buttons.addWidget(findings_btn)
        buttons.addStretch(1)
        mid.addStretch(1)
        mid.addLayout(buttons)
        hl.addLayout(mid, 1)
        stats = QGridLayout()
        stats.setHorizontalSpacing(18)
        stats.setVerticalSpacing(4)
        self.hero_stats = {}
        for i, (key, caption) in enumerate((("findings", "Findings"), ("failed", "Failed checks"),
                                            ("passed", "Checks passed"), ("modules", "Modules scored"))):
            value = label("0", "statValue")
            value.setStyleSheet("color: #ffc91f; font-size: 26pt;")
            stats.addWidget(value, (i // 2) * 2, i % 2)
            stats.addWidget(label(caption, "muted"), (i // 2) * 2 + 1, i % 2)
            self.hero_stats[key] = value
        hl.addLayout(stats)
        layout.addWidget(hero)

        row = QHBoxLayout()
        row.setSpacing(14)
        sev_card, sl = card()
        sl.addLayout(section_title("Findings by severity", "alert"))
        self.sev_bars = SeverityBars()
        sl.addWidget(self.sev_bars, 1)
        row.addWidget(sev_card, 3)
        chk_card, cl = card()
        cl.addLayout(section_title("Checks", "check"))
        self.donut = Donut(132)
        cl.addWidget(self.donut, 1)
        row.addWidget(chk_card, 2)
        layout.addLayout(row)

        cat_card, catl = card()
        catl.addLayout(section_title("Scores by category", "grid"))
        grid = QGridLayout()
        grid.setSpacing(10)
        self.tiles = {}
        for i, c in enumerate(CATEGORIES):
            tile = CategoryTile(c)
            self.tiles[c] = tile
            grid.addWidget(tile, i // 3, i % 3)
        catl.addLayout(grid)
        layout.addWidget(cat_card)

        mod_card, ml = card()
        ml.addLayout(section_title("Modules", "flow"))
        self.modules = _table(["Module", "Result", "Score", "Passed", "Failed", "Findings", "Time", "Outcome"], 7)
        self.modules.setSelectionMode(QTableWidget.NoSelection)
        self.modules.setItemDelegateForColumn(1, PillDelegate(self.modules))
        self.modules.setItemDelegateForColumn(2, MeterDelegate(self.modules))
        self.modules.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
        self.modules.setColumnWidth(2, 140)
        self.modules.setMinimumHeight(390)
        ml.addWidget(self.modules)
        layout.addWidget(mod_card)
        self.tabs.addTab(scroll, "Overview")

    # ------------------------------------------------------------------ findings
    def _build_findings(self) -> None:
        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 14, 0, 0)
        filters = QHBoxLayout()
        self.sev_filter = QComboBox()
        self.sev_filter.addItems(["All severities"] + [s.value for s in SEVERITY_ORDER])
        self.mod_filter = QComboBox()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search findings by text, file or rule...")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", theme.MUTED), QLineEdit.LeadingPosition)
        self.count = chip("")
        for w in (self.sev_filter, self.mod_filter):
            filters.addWidget(w)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.count)
        layout.addLayout(filters)
        split = QSplitter(Qt.Horizontal)
        self.findings = _table(["Severity", "Module", "Finding", "Location"], 2)
        self.findings.setItemDelegateForColumn(0, PillDelegate(self.findings))
        self._fixed(self.findings, {1: 170, 3: 190})
        split.addWidget(self.findings)
        detail_card, dl = card(margins=14)
        dl.addLayout(section_title("Details and suggested fix", "info"))
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(False)
        self.detail.setPlaceholderText("Select a finding to see the explanation and the suggested fix.")
        dl.addWidget(self.detail, 1)
        split.addWidget(detail_card)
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
        layout.setContentsMargins(0, 14, 0, 0)
        filters = QHBoxLayout()
        self.status_filter = QComboBox()
        self.status_filter.addItems(["All results", "Failed and warnings"] + [s.value for s in Status])
        self.check_count = chip("")
        filters.addWidget(self.status_filter)
        filters.addStretch(1)
        filters.addWidget(self.check_count)
        layout.addLayout(filters)
        split = QSplitter(Qt.Horizontal)
        self.checks = _table(["Result", "Module", "Check", "Detail", "Time"], 3)
        self.checks.setItemDelegateForColumn(0, PillDelegate(self.checks))
        self._fixed(self.checks, {1: 190, 2: 300})
        split.addWidget(self.checks)
        diag_card, dl = card(margins=14)
        dl.addLayout(section_title("Diagnosis", "search"))
        self.diagnosis = QTextBrowser()
        self.diagnosis.setPlaceholderText("Select a failed check to see the likely causes, the failed assertion and the endpoint.")
        dl.addWidget(self.diagnosis, 1)
        split.addWidget(diag_card)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        layout.addWidget(split, 1)
        self.status_filter.currentIndexChanged.connect(lambda _: self._fill_checks())
        self.checks.itemSelectionChanged.connect(self._show_diagnosis)
        self.tabs.addTab(host, "Passed and failed checks")

    def _build_measurements(self) -> None:
        host = QWidget()
        layout = QHBoxLayout(host)
        layout.setContentsMargins(0, 14, 0, 0)
        layout.setSpacing(14)
        m_card, ml = card()
        ml.addLayout(section_title("Measurements", "gauge"))
        self.measurements = _table(["Module", "Measurement", "Value"], 1)
        self.measurements.setSelectionMode(QTableWidget.NoSelection)
        ml.addWidget(self.measurements, 1)
        layout.addWidget(m_card, 3)
        l_card, ll = card()
        ll.addLayout(section_title("Testing limitations", "info"))
        ll.addWidget(label("What this assessment could not check, so a pass is never over-stated.", "muted", wrap=True))
        self.limits = QTextBrowser()
        ll.addWidget(self.limits, 1)
        layout.addWidget(l_card, 2)
        self.tabs.addTab(host, "Measurements and limitations")

    # ------------------------------------------------------------------ data
    def restyle(self) -> None:
        self.refresh()
        self._show_finding()

    def refresh(self) -> None:
        a = self.main.assessment
        self.tabs.setVisible(a is not None)
        self.empty.setVisible(a is None)
        if a is None:
            return
        self.ring.set(a.overall_score, f"Grade {grade(a.overall_score)}")
        duration = (a.finished - a.started).total_seconds() if a.finished else 0
        self.project_title.setText(a.project_name)
        while self.chips.count():
            item = self.chips.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for text in (a.framework, a.language, f"{a.started:%d %b %Y, %H:%M}", f"{duration:.0f}s") + (("Cancelled",) if a.cancelled else ()):
            if text:
                self.chips.addWidget(chip(text))
        self.chips.addStretch(1)
        sev = a.severity_counts()
        tests = a.test_counts()
        serious = sev[Severity.CRITICAL] + sev[Severity.HIGH]
        score = a.overall_score
        if a.cancelled:
            verdict = "The assessment was cancelled, so these results are partial."
        elif score is None:
            verdict = "Not enough modules ran to give an overall score."
        elif serious:
            verdict = (f"Needs attention: {serious} critical or high finding{'s' if serious != 1 else ''} "
                       "should be fixed before release.")
        elif score >= 80:
            verdict = "Looking healthy. Review the remaining findings when you have time."
        else:
            verdict = "Some areas need work. Start with the lowest-scoring categories below."
        self.verdict.setText(verdict)
        self.hero_stats["findings"].setText(str(sum(sev.values())))
        self.hero_stats["failed"].setText(str(tests[Status.FAILED]))
        self.hero_stats["passed"].setText(str(tests[Status.PASSED]))
        self.hero_stats["modules"].setText(f"{sum(1 for r in a.results if r.score is not None)}/{len(a.results)}")
        self.sev_bars.set([(s.value, sev[s], SEVERITY_TONE[s]) for s in SEVERITY_ORDER])
        self.donut.set([(s.value, tests[s], STATUS_TONE[s]) for s in
                        (Status.PASSED, Status.WARNING, Status.FAILED, Status.INCONCLUSIVE, Status.NOT_TESTED)])
        for c, tile in self.tiles.items():
            tile.set(a.category_status.get(c, Status.NOT_TESTED), a.category_scores.get(c))
        self.modules.setRowCount(len(a.results))
        for i, r in enumerate(a.results):
            status = r.status or Status.INCONCLUSIVE
            name = cell(r.name)
            name.setIcon(icons.icon(icons.ENGINE_ICONS.get(r.engine_id, "cog"), theme.ACCENT, size=16))
            self.modules.setItem(i, 0, name)
            self.modules.setItem(i, 1, pill_item(status.value, STATUS_TONE[status]))
            self.modules.setItem(i, 2, score_item(r.score))
            self.modules.setItem(i, 3, cell(str(r.count(Status.PASSED))))
            self.modules.setItem(i, 4, cell(str(r.count(Status.FAILED))))
            self.modules.setItem(i, 5, cell(str(len(r.findings))))
            self.modules.setItem(i, 6, cell(f"{r.duration_s:.1f}s"))
            self.modules.setItem(i, 7, cell(r.summary, True))
        self.mod_filter.blockSignals(True)
        current = self.mod_filter.currentText()
        self.mod_filter.clear()
        self.mod_filter.addItems(["All modules"] + [r.name for r in a.results if r.findings])
        if current:
            self.mod_filter.setCurrentText(current)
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
            self.findings.setItem(i, 0, pill_item(f.severity.value, SEVERITY_TONE[f.severity]))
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
        box = theme.TABLE_ALT
        parts = [f"<p style='margin:0;'><span style='color:{color}; font-weight:bold; font-size:12pt;'>"
                 f"&#9679; {f.severity.value.upper()}</span> &nbsp;<span style='color:{theme.MUTED};'>{escape(r.name)}</span></p>",
                 f"<h2 style='margin-top:4px; margin-bottom:6px;'>{escape(f.title)}</h2>"]
        if f.location:
            parts.append(f"<p style='color:{theme.MUTED}; font-family:Consolas,monospace;'>{escape(f.location)}</p>")
        if f.description:
            parts.append(f"<p style='font-weight:bold; color:{theme.ACCENT}; margin-bottom:2px;'>WHAT WAS FOUND</p>"
                         f"<p style='margin-top:0;'>{escape(f.description)}</p>")
        if f.evidence:
            parts.append(f"<p style='font-weight:bold; color:{theme.ACCENT}; margin-bottom:2px;'>EVIDENCE</p>"
                         f"<table width='100%' cellpadding='8' style='background-color:{box};'><tr><td>"
                         f"<span style='font-family:Consolas,monospace;'>{escape(f.evidence)}</span></td></tr></table>")
        if f.recommendation:
            parts.append(f"<p style='font-weight:bold; color:{theme.GREEN}; margin-bottom:2px;'>SUGGESTED FIX</p>"
                         f"<p style='margin-top:0;'>{escape(f.recommendation)}</p>")
        if f.rule:
            parts.append(f"<p style='color:{theme.MUTED}; font-size:11pt;'>Rule: {escape(f.rule)}</p>")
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
        self.check_rows = rows
        self.checks.setRowCount(len(rows))
        for i, (r, t) in enumerate(rows):
            self.checks.setItem(i, 0, pill_item(t.status.value, STATUS_TONE[t.status]))
            self.checks.setItem(i, 1, cell(r.name))
            self.checks.setItem(i, 2, cell(t.name, True))
            self.checks.setItem(i, 3, cell(t.detail, True))
            time_item = cell(f"{t.duration_ms:.0f} ms" if t.duration_ms else "")
            time_item.setForeground(QColor(theme.MUTED))
            self.checks.setItem(i, 4, time_item)
        self.check_count.setText(f"{len(rows)} of {sum(len(r.tests) for r in a.results)} checks")
        self.diagnosis.clear()
        if rows:
            self.checks.selectRow(0)
            self._show_diagnosis()

    def _show_diagnosis(self) -> None:
        row = self.checks.currentRow()
        rows = getattr(self, "check_rows", [])
        if row < 0 or row >= len(rows):
            return
        r, t = rows[row]
        head = f"<p style='color:{theme.MUTED};'>{escape(r.name)}</p><h3 style='margin-top:2px;'>{escape(t.name)}</h3>"
        if t.status in (Status.PASSED, Status.NOT_TESTED):
            note = ("This check passed." if t.status == Status.PASSED else
                    "This check was not run: " + escape(t.detail or "see the module's limitations."))
            self.diagnosis.setHtml(head + f"<p>{note}</p>")
            return
        d = diagnose(t.name, t.detail, t.context)
        self.diagnosis.setHtml(head + f"<p><b>Detail</b><br>{escape(t.detail)}</p>" + as_html(d, theme.MUTED, theme.ACCENT))


