"""D. Testing Progress - live view of the running assessment with safe cancellation."""
from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (QHBoxLayout, QHeaderView, QPlainTextEdit, QProgressBar, QPushButton, QSplitter,
                             QTableWidget, QVBoxLayout, QWidget)

from core.models import EngineResult, Status
from engines import all_engines
from ui import theme
from ui.widgets import Page, card, cell, colored, label, set_icon


class TestingProgressPage(Page):
    __test__ = False

    def __init__(self, main) -> None:
        super().__init__("Testing Progress", "", scroll=False)
        self.main = main
        self.rows: dict[str, int] = {}

        top, tl = card()
        head = QHBoxLayout()
        box = QVBoxLayout()
        box.setSpacing(2)
        self.current = label("No assessment is running.", "sectionTitle")
        self.activity = label("Start one from Testing Configuration.", "muted")
        box.addWidget(self.current)
        box.addWidget(self.activity)
        head.addLayout(box, 1)
        self.counts = label("", "muted")
        head.addWidget(self.counts)
        self.cancel_btn = QPushButton("Cancel safely")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.setEnabled(False)
        set_icon(self.cancel_btn, "stop")
        self.cancel_btn.clicked.connect(self._cancel)
        self.results_btn = QPushButton("View results")
        self.results_btn.setObjectName("primary")
        self.results_btn.setEnabled(False)
        set_icon(self.results_btn, "chart")
        self.results_btn.clicked.connect(lambda: main.go("results"))
        head.addWidget(self.cancel_btn)
        head.addWidget(self.results_btn)
        tl.addLayout(head)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setFormat("%p%")
        tl.addWidget(self.bar)
        self.body.addWidget(top)

        split = QSplitter(Qt.Horizontal)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Module", "State", "Score", "Outcome"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        split.addWidget(self.table)
        log_host = QWidget()
        ll = QVBoxLayout(log_host)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(6)
        ll.addWidget(label("Activity log (cleared when the session ends)", "muted"))
        self.log = QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(4000)
        ll.addWidget(self.log)
        split.addWidget(log_host)
        split.setStretchFactor(0, 5)
        split.setStretchFactor(1, 4)
        self.body.addWidget(split, 1)

    # ------------------------------------------------------------------
    def begin(self, selected: list[str]) -> None:
        self.log.clear()
        self.bar.setValue(0)
        self.rows.clear()
        engines = [e for e in all_engines() if e.id in selected]
        self.table.setRowCount(len(engines))
        for i, engine in enumerate(engines):
            self.rows[engine.id] = i
            self.table.setItem(i, 0, cell(engine.name))
            self.table.setItem(i, 1, colored("Queued", theme.GREY))
            self.table.setItem(i, 2, cell(""))
            self.table.setItem(i, 3, cell(""))
        self.done = self.failed = 0
        self.total = len(engines)
        self.current.setText("Preparing isolated environment...")
        self.activity.setText("")
        self._counts()
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.setText("Cancel safely")
        self.results_btn.setEnabled(False)

    def engine_started(self, engine_id: str, name: str, index: int, total: int) -> None:
        self.current.setText(f"Running module {index} of {total}: {name}")
        self.activity.setText("Starting...")
        row = self.rows.get(engine_id)
        if row is not None:
            self.table.setItem(row, 1, colored("Running", theme.ACCENT))
            self.table.scrollToItem(self.table.item(row, 0))
        self.append(f"=== {name} ===")

    def engine_finished(self, result: EngineResult, index: int, total: int) -> None:
        row = self.rows.get(result.engine_id)
        status = result.status or Status.INCONCLUSIVE
        if row is not None:
            self.table.setItem(row, 1, colored(status.value, theme.STATUS_COLOR[status]))
            score = cell("–" if result.score is None else f"{result.score:.0f}")
            score.setForeground(QColor(theme.score_color(result.score)))
            self.table.setItem(row, 2, score)
            self.table.setItem(row, 3, cell(result.summary, True))
        self.done += 1
        if status == Status.FAILED:
            self.failed += 1
        self._counts()
        self.append(f"{result.name}: {status.value} - {result.summary}")

    def _counts(self) -> None:
        self.counts.setText(f"{self.done} of {self.total} completed · {self.failed} failed")

    def append(self, text: str) -> None:
        self.log.appendPlainText(text)
        if not text.startswith(("===", "  ")):
            self.activity.setText(text[:140])

    def set_progress(self, value: int) -> None:
        self.bar.setValue(value)

    def _cancel(self) -> None:
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("Cancelling...")
        self.current.setText("Cancelling: stopping processes and containers...")
        self.main.cancel_assessment()

    def finish(self, cancelled: bool, error: str = "") -> None:
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("Cancel safely")
        self.results_btn.setEnabled(not error)
        if error:
            self.current.setText("The assessment stopped because of an error.")
            self.activity.setText(error[:200])
        elif cancelled:
            self.current.setText("Assessment cancelled. Partial results are available.")
            self.activity.setText("Temporary run artifacts were removed.")
        else:
            self.bar.setValue(100)
            self.current.setText("Assessment complete.")
            self.activity.setText("Temporary run artifacts were removed. Results stay in memory until you close the app.")
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 1)
            if item and item.text() in ("Queued", "Running"):
                self.table.setItem(row, 1, colored("Not run", theme.GREY))

    def restyle(self) -> None:
        """Re-colour the state and score cells after a light/dark switch."""
        tones = {"Queued": theme.GREY, "Not run": theme.GREY, "Running": theme.ACCENT}
        tones.update({s.value: c for s, c in theme.STATUS_COLOR.items()})
        for row in range(self.table.rowCount()):
            state = self.table.item(row, 1)
            if state and state.text() in tones:
                state.setForeground(QColor(tones[state.text()]))
            score = self.table.item(row, 2)
            if score and score.text():
                value = None if score.text() == "–" else float(score.text())
                score.setForeground(QColor(theme.score_color(value)))

    def reset(self) -> None:
        self.log.clear()
        self.table.setRowCount(0)
        self.bar.setValue(0)
        self.counts.setText("")
        self.current.setText("No assessment is running.")
        self.activity.setText("Start one from Testing Configuration.")
        self.results_btn.setEnabled(False)
