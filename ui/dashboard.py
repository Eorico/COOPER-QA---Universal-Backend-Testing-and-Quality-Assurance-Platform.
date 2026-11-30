"""A. Dashboard - session statistics that live only in application memory."""
from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout

from core.result_normalizer import grade
from ui import theme
from ui.widgets import Page, ScoreRing, StatCard, banner, card, label, on_theme, section_title, set_icon, set_kind


class DashboardPage(Page):
    def __init__(self, main) -> None:
        super().__init__("Welcome to COOPER QA", "Universal Backend Testing and Quality Assurance Platform. "
                         "Three steps: pick a project, choose the tests, read the results.")
        self.main = main
        steps_card, steps = card(QHBoxLayout, spacing=18)
        self.step_badges = []
        self.select_btn = set_icon(QPushButton("Select project"), "folder")
        self.configure_btn = set_icon(QPushButton("Choose tests"), "sliders")
        self.view_btn = set_icon(QPushButton("See results"), "chart")
        for number, title, hint, button, target in (
            (1, "Pick your project", "A folder, a ZIP file or a Git repository. Your original files are never changed.",
             self.select_btn, "project"),
            (2, "Choose what to test", "Run everything, or tick only the checks you want.", self.configure_btn, "config"),
            (3, "Read the results", "Scores, what went wrong, and how to fix it.", self.view_btn, "results"),
        ):
            column = QVBoxLayout()
            column.setSpacing(6)
            head = QHBoxLayout()
            badge = label(str(number), "stepNumber")
            badge.setAlignment(Qt.AlignCenter)
            self.step_badges.append(badge)
            head.addWidget(badge)
            head.addWidget(label(title, "sectionTitle"), 1)
            column.addLayout(head)
            column.addWidget(label(hint, "muted", wrap=True))
            column.addStretch(1)
            button.clicked.connect(lambda _=False, t=target: main.go(t))
            column.addWidget(button)
            steps.addLayout(column, 1)
        self.body.addWidget(steps_card)

        stats = QHBoxLayout()
        stats.setSpacing(12)
        self.cards = {
            "executed": StatCard("Tests executed this session", "TEXT", "pulse"),
            "passed": StatCard("Passed", "GREEN", "check"),
            "failed": StatCard("Failed", "RED", "x"),
            "warnings": StatCard("Warnings", "AMBER", "alert"),
            "security": StatCard("Security findings", "VIOLET", "shield"),
        }
        for c in self.cards.values():
            stats.addWidget(c)
        self.body.addLayout(stats)

        row = QHBoxLayout()
        row.setSpacing(12)
        project_card, pl = card()
        pl.addLayout(section_title("Current project", "folder"))
        self.project_grid = QGridLayout()
        self.project_grid.setHorizontalSpacing(18)
        self.project_grid.setVerticalSpacing(6)
        self.project_values = {}
        for i, key in enumerate(("Name", "Framework", "Language", "Source", "Files", "Lines of code", "Endpoints", "Dependencies")):
            self.project_grid.addWidget(label(key, "muted"), i, 0)
            value = label("–", selectable=True)
            value.setWordWrap(True)
            self.project_values[key] = value
            self.project_grid.addWidget(value, i, 1)
        self.project_grid.setColumnStretch(1, 1)
        pl.addLayout(self.project_grid)
        pl.addStretch(1)
        buttons = QHBoxLayout()
        self.end_btn = QPushButton("End session and clean up")
        self.end_btn.setObjectName("danger")
        set_icon(self.end_btn, "trash")
        self.end_btn.setToolTip("Removes the temporary project copy, results and all temporary files now.")
        self.end_btn.clicked.connect(main.end_session)
        buttons.addStretch(1)
        buttons.addWidget(self.end_btn)
        pl.addLayout(buttons)
        row.addWidget(project_card, 3)

        score_card, sl = card()
        sl.addLayout(section_title("Latest assessment", "gauge"))
        self.ring = ScoreRing(150)
        sl.addWidget(self.ring, 0, Qt.AlignHCenter)
        self.score_note = label("No assessment has been run yet.", "muted", wrap=True)
        self.score_note.setAlignment(Qt.AlignHCenter)
        sl.addWidget(self.score_note)
        self.results_btn = set_icon(QPushButton("Open results"), "chart")
        self.results_btn.clicked.connect(lambda: main.go("results"))
        sl.addWidget(self.results_btn)
        sl.addStretch(1)
        row.addWidget(score_card, 1)
        self.body.addLayout(row)

        env_card, el = card()
        el.addLayout(section_title("Environment", "cog"))
        el.addWidget(label("Optional tools extend what COOPER QA can check. Anything missing is reported as "
                           "Not Tested rather than guessed.", "muted", wrap=True))
        self.env_layout = QVBoxLayout()
        self.env_layout.setSpacing(4)
        self.env_layout.addWidget(label("Checking available tools...", "muted"))
        el.addLayout(self.env_layout)
        self.body.addWidget(env_card)
        self.body.addWidget(banner("Private by design: statistics, results and project copies exist only in memory and a "
                                   "temporary folder. Everything is erased when you close COOPER QA."))
        self.body.addStretch(1)
        self._env_rows = None
        on_theme(self, lambda: self._env_rows and self.set_environment(self._env_rows))
        self.refresh()

    def set_environment(self, rows: list) -> None:
        self._env_rows = rows
        while self.env_layout.count():
            item = self.env_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for name, ok, message in rows:
            line = label(f'<span style="color:{theme.GREEN if ok else theme.AMBER};"><b>&#8226;</b></span>&nbsp; '
                         f'<b>{name}</b> &nbsp;<span style="color:{theme.MUTED};">{message}</span>', wrap=True)
            line.setTextFormat(Qt.RichText)
            self.env_layout.addWidget(line)

    def refresh(self) -> None:
        stats = self.main.stats
        for key, widget in self.cards.items():
            widget.set(stats.get(key, 0))
        p = self.main.project
        values = {
            "Name": p.name, "Framework": f"{p.framework}  ({p.confidence:.0%} confidence)", "Language": p.language,
            "Source": p.origin, "Files": f"{p.file_count:,}", "Lines of code": f"{p.loc:,}",
            "Endpoints": str(len(p.endpoints)), "Dependencies": str(len(p.dependencies)),
        } if p else {}
        for key, widget in self.project_values.items():
            widget.setText(values.get(key, "–"))
        a = self.main.assessment
        self.configure_btn.setEnabled(p is not None)
        self.view_btn.setEnabled(a is not None)
        self.results_btn.setEnabled(a is not None)
        self.end_btn.setEnabled(p is not None or a is not None)
        # Highlight the next thing to do; finished steps turn black.
        current = 0 if p is None else 1 if a is None else 2
        for i, (badge, button) in enumerate(zip(self.step_badges, (self.select_btn, self.configure_btn, self.view_btn))):
            name = "stepNumberDone" if i < current else "stepNumber"
            if badge.objectName() != name:
                badge.setObjectName(name)
                badge.style().unpolish(badge)
                badge.style().polish(badge)
            set_kind(button, "primary" if i == current else "")
        if a:
            self.ring.set(a.overall_score, f"Grade {grade(a.overall_score)}")
            sev = a.severity_counts()
            self.score_note.setText(f"{a.project_name} · {a.finished:%H:%M}\n"
                                    f"{sum(sev.values())} findings across {sum(1 for r in a.results if r.score is not None)} scored modules")
        else:
            self.ring.set(None)
            self.score_note.setText("No assessment has been run yet.")
