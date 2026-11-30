"""J. Custom Tests - add your own tests to the assessment.

Code tests must be written in the project's language, use a test framework the project declares, follow the
framework's file naming and pass validation before they can join an assessment. API checks come from the
API Client (requests with "Include in assessment" ticked).
"""
from __future__ import annotations

import re
from html import escape

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem,
                             QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QTextBrowser, QVBoxLayout, QWidget)

from core import custom_tests as ct
from ui import pixel, theme
from ui.widgets import Page, banner, card, chip, label, on_theme, section_title, set_icon

LANGUAGES = ["Python", "JavaScript", "TypeScript", "Java", "C#", "PHP"]
EXT = {"Python": ".py", "JavaScript": ".test.js", "TypeScript": ".test.ts", "Java": "Test.java", "C#": "Tests.cs",
       "PHP": "Test.php"}


class CustomTestsPage(Page):
    def __init__(self, main) -> None:
        super().__init__("Custom Tests", "Add your own tests to the assessment. Code tests are validated against the "
                         "project (language, test package, naming, syntax) and only ever run inside the isolated container.")
        self.main = main
        self.tests: list[ct.CustomCodeTest] = main.custom_tests
        self.current: ct.CustomCodeTest | None = None

        split = QSplitter(Qt.Horizontal)
        left, ll = card(spacing=8)
        left.setMinimumWidth(260)
        left.setMaximumWidth(340)
        ll.addLayout(section_title("Your test files", "puzzle"))
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.currentRowChanged.connect(self._select)
        ll.addWidget(self.list, 1)
        row = QHBoxLayout()
        add = set_icon(QPushButton("New test"), "plus")
        add.setObjectName("primary")
        add.clicked.connect(self._new)
        rem = set_icon(QPushButton("Remove"), "trash")
        rem.clicked.connect(self._remove)
        set_icon(add, "plus")
        row.addWidget(add)
        row.addWidget(rem)
        ll.addLayout(row)
        ll.addSpacing(6)
        ll.addLayout(section_title("API checks", "send"))
        self.api_list = QListWidget()
        self.api_list.setMaximumHeight(170)
        ll.addWidget(self.api_list)
        open_client = set_icon(QPushButton("Open API Client"), "send")
        open_client.clicked.connect(lambda: main.go("api"))
        ll.addWidget(open_client)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(12)
        self.no_project = banner("Load a project first: custom tests are validated against its language and dependencies.")
        rl.addWidget(self.no_project)
        form_card, fl = card(spacing=8)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Short name, e.g. Order totals")
        self.language = QComboBox()
        self.language.addItems(LANGUAGES)
        self.language.currentTextChanged.connect(self._language_changed)
        self.framework = QComboBox()
        self.framework.currentTextChanged.connect(self._framework_changed)
        self.filename = QLineEdit()
        self.project_hint = chip("")
        for i, (cap, w) in enumerate((("Name", self.name), ("Language", self.language), ("Test package", self.framework),
                                      ("File name", self.filename))):
            grid.addWidget(label(cap, "muted"), i, 0)
            grid.addWidget(w, i, 1)
        grid.addWidget(self.project_hint, 1, 2)
        grid.setColumnStretch(1, 1)
        fl.addLayout(grid)
        self.fw_hint = label("", "muted", wrap=True)
        fl.addWidget(self.fw_hint)
        rl.addWidget(form_card)

        code_card, cl = card(spacing=8)
        head = QHBoxLayout()
        head.addLayout(section_title("Test code", "document"), 1)
        template = QPushButton("Insert template")
        template.clicked.connect(self._template)
        head.addWidget(template)
        cl.addLayout(head)
        self.code = QPlainTextEdit()
        self.code.setFont(pixel.font(14, mono=True))
        self.code.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.code.setPlaceholderText("Write your test here, or insert the template for the chosen package.")
        cl.addWidget(self.code, 1)
        actions = QHBoxLayout()
        self.include = QCheckBox("Include in the next assessment")
        self.include.setChecked(True)
        actions.addWidget(self.include)
        actions.addStretch(1)
        validate = QPushButton("Validate")
        validate.setObjectName("primary")
        set_icon(validate, "check")
        validate.clicked.connect(self._validate)
        actions.addWidget(validate)
        cl.addLayout(actions)
        rl.addWidget(code_card, 3)

        res_card, vl = card(spacing=6)
        vl.addLayout(section_title("Validation", "shield"))
        self.report = QTextBrowser()
        self.report.setMinimumHeight(150)
        vl.addWidget(self.report)
        rl.addWidget(res_card, 2)
        split.addWidget(right)
        split.setSizes([300, 900])
        self.body.addWidget(split, 1)
        on_theme(self, self._fill_list)
        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        p = self.main.project
        self.no_project.setVisible(p is None)
        self.project_hint.setText(f"Project: {p.language}" if p else "No project")
        self._fill_list()
        self._fill_api()
        if self.current is None and self.tests:
            self.list.setCurrentRow(0)
        elif not self.tests:
            self._show(None)

    def _fill_list(self) -> None:
        self.list.blockSignals(True)
        row = self.list.currentRow()
        self.list.clear()
        for t in self.tests:
            state = "valid" if t.valid else "not validated" if not t.checks else "invalid"
            item = QListWidgetItem(f"{t.name}\n{t.framework} · {t.filename} · {state}")
            item.setForeground(QColor(theme.GREEN if t.valid else theme.RED if t.checks else theme.MUTED))
            self.list.addItem(item)
        if 0 <= row < self.list.count():
            self.list.setCurrentRow(row)
        self.list.blockSignals(False)

    def _fill_api(self) -> None:
        self.api_list.clear()
        reqs = [r for r in self.main.api_requests if r.include_in_assessment]
        if not reqs:
            self.api_list.addItem("None yet: tick 'Include in assessment' on a request in the API Client.")
        for r in reqs:
            self.api_list.addItem(f"{r.method:<7}{r.name}  ({len(r.assertions)} test{'s' if len(r.assertions) != 1 else ''})")

    def _select(self, row: int) -> None:
        if self.current is not None:
            self._store(self.current)
        self._show(self.tests[row] if 0 <= row < len(self.tests) else None)

    def _show(self, t: ct.CustomCodeTest | None) -> None:
        self.current = t
        for w in (self.name, self.language, self.framework, self.filename, self.code, self.include):
            w.setEnabled(t is not None)
        if t is None:
            self.report.setHtml("<p>Create a test with <b>New test</b>.</p>")
            return
        self.name.setText(t.name)
        self.language.setCurrentText(t.language)
        self._language_changed(t.language)
        self.framework.setCurrentText(t.framework)
        self.filename.setText(t.filename)
        self.code.setPlainText(t.code)
        self.include.setChecked(t.include)
        self._render(t)

    def _store(self, t: ct.CustomCodeTest) -> None:
        changed = (t.code != self.code.toPlainText() or t.filename != self.filename.text().strip()
                   or t.framework != self.framework.currentText() or t.language != self.language.currentText())
        t.name = self.name.text().strip() or "My test"
        t.language = self.language.currentText()
        t.framework = self.framework.currentText() or t.framework
        t.filename = self.filename.text().strip()
        t.code = self.code.toPlainText()
        t.include = self.include.isChecked()
        if changed:
            t.valid, t.checks = False, []      # edits always need a fresh validation

    def _language_changed(self, language: str) -> None:
        self.framework.blockSignals(True)
        current = self.framework.currentText()
        self.framework.clear()
        names = [f.name for f in ct.frameworks_for(language)]
        self.framework.addItems(names)
        if current in names:
            self.framework.setCurrentText(current)
        self.framework.blockSignals(False)
        self._framework_changed(self.framework.currentText())

    def _framework_changed(self, name: str) -> None:
        fw = ct.BY_NAME.get(name)
        if not fw:
            self.fw_hint.setText("")
            return
        need = "provided in the container" if fw.provided else "must be declared: " + " or ".join(fw.packages[:2])
        self.fw_hint.setText(f"{fw.name}: file named like {fw.file_hint}; needs {fw.usage_hint}; package {need}.")

    def _template(self) -> None:
        fw = ct.BY_NAME.get(self.framework.currentText())
        if not fw:
            return
        if self.code.toPlainText().strip() and QMessageBox.question(
                self, "Replace code", "Replace the current code with the template?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.code.setPlainText(fw.template)
        stem = {"Python": "test_custom.py", "JavaScript": "custom.test.js", "TypeScript": "custom.test.ts",
                "Java": "ExampleTest.java", "C#": "ExampleTests.cs", "PHP": "ExampleTest.php"}[self.language.currentText()]
        if not self.filename.text().strip() or not re.match(fw.file_rx, self.filename.text().strip()):
            self.filename.setText(stem)

    def _new(self) -> None:
        if self.current is not None:
            self._store(self.current)
        p = self.main.project
        lang = p.language if p and p.language in LANGUAGES else "Python"
        fws = ct.frameworks_for(lang)
        deps = {d.name.lower() for d in (p.dependencies if p else [])}
        fw = next((f for f in fws if any(pk in deps for pk in f.packages)), fws[0])
        stem = {"Python": "test_custom.py", "JavaScript": "custom.test.js", "TypeScript": "custom.test.ts",
                "Java": "ExampleTest.java", "C#": "ExampleTests.cs", "PHP": "ExampleTest.php"}[lang]
        t = ct.CustomCodeTest(name=f"Custom test {len(self.tests) + 1}", language=lang, framework=fw.name,
                              filename=stem, code=fw.template)
        self.tests.append(t)
        self.current = None
        self._fill_list()
        self.list.setCurrentRow(len(self.tests) - 1)
        if self.current is None:
            self._select(len(self.tests) - 1)

    def _remove(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.tests):
            del self.tests[row]
            self.current = None
            self._fill_list()
            if self.tests:
                self.list.setCurrentRow(min(row, len(self.tests) - 1))
            else:
                self._show(None)

    def _validate(self) -> None:
        if self.current is None:
            return
        self._store(self.current)
        ct.validate(self.current, self.main.project)
        self._render(self.current)
        self._fill_list()
        state = "valid and will run in the next assessment" if self.current.valid and self.current.include else \
            "valid" if self.current.valid else "not valid yet"
        self.main.statusBar().showMessage(f"{self.current.filename}: {state}.", 6000)

    def _render(self, t: ct.CustomCodeTest) -> None:
        if not t.checks:
            self.report.setHtml("<p>Not validated yet. Click <b>Validate</b> to check the test against the project.</p>")
            return
        rows = []
        for c in t.checks:
            word, col = ("PASS", theme.GREEN) if c.ok else ("FAIL", theme.RED) if c.ok is False else ("NOTE", theme.AMBER)
            rows.append(f"<tr><td style='color:{col}; font-weight:bold;' width='60'>{word}</td><td><b>{escape(c.name)}</b>"
                        f"<br><span style='color:{theme.MUTED};'>{escape(c.message)}</span></td></tr>")
        verdict = ("<p style='color:%s; font-weight:bold;'>Valid: this test will run inside the isolated container "
                   "during the next assessment.</p>" % theme.GREEN) if t.valid else \
            ("<p style='color:%s; font-weight:bold;'>Not valid: fix the failed checks and validate again.</p>" % theme.RED)
        self.report.setHtml(verdict + "<table cellpadding='4' width='100%'>" + "".join(rows) + "</table>")

    def collect(self) -> list[ct.CustomCodeTest]:
        if self.current is not None:
            self._store(self.current)
        return [t for t in self.tests if t.valid and t.include]
