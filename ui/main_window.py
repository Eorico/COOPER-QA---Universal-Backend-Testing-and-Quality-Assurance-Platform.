"""Main window: navigation, in-memory session state and lifecycle (start, cancel, clean up)."""
from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton,
                             QStackedWidget, QVBoxLayout, QWidget)

from core.execution_manager import ExecutionManager
from core.models import Assessment, ProjectInfo, RunConfig, Status
from ui import icons, theme
from ui.dashboard import DashboardPage
from ui.flow_graph import FlowGraphPage
from ui.project_selection import ProjectSelectionPage
from ui.report_viewer import ReportViewerPage
from ui.results_dashboard import ResultsDashboardPage
from ui.testing_configuration import TestingConfigurationPage
from ui.testing_progress import TestingProgressPage
from ui.theme import asset
from ui.mascot import CatMascot, logo_pixmap
from ui.widgets import label
from ui.workers import AssessmentWorker, EnvironmentWorker, ProjectLoadWorker
from ui.workshop import WorkshopPage
from ui.api_client import ApiClientPage
from ui.custom_tests_page import CustomTestsPage
from utils.cleanup import CleanupRegistry

SECURITY_ENGINES = {"vulnerability", "security", "penetration", "authentication"}
MOOD_IDLE = "Cooper is keeping watch."
NAV_TIPS = {
    "dashboard": "Start here: session summary and the three steps.",
    "project": "Step 1: choose the backend project to check.",
    "config": "Step 2: choose which tests to run.",
    "progress": "Step 3: watch the tests run. You can cancel safely.",
    "results": "Step 4: scores, findings and how to fix them.",
    "report": "Step 5: preview the report and save it where you want.",
    "api": "Send requests to your API like Postman: params, headers, body, auth, tests and variables.",
    "custom": "Add your own validated test files and API checks to the assessment.",
    "flow": "How the testing modules work together to check your backend.",
    "workshop": "Cooper's workshop: one cat worker per testing module, live while tests run.",
}
NAV = [("dashboard", "Dashboard"), ("project", "Project Selection"), ("config", "Testing Configuration"),
       ("progress", "Testing Progress"), ("results", "Results Dashboard"), ("report", "Report Viewer"),
       ("api", "API Client"), ("custom", "Custom Tests"), ("flow", "Testing Flow"), ("workshop", "Cat Workshop")]
NAV_ICONS = {"dashboard": "dashboard", "project": "folder", "config": "sliders", "progress": "pulse",
             "results": "chart", "report": "document", "flow": "flow", "workshop": "cat", "api": "send",
             "custom": "puzzle"}
TOOLS = ("api", "custom")
EXPLORE = ("flow", "workshop")
LIVE_PAGES = ("progress", "flow", "workshop")


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("COOPER QA - Universal Backend Testing and Quality Assurance Platform")
        self.setWindowIcon(QIcon(asset("icon.ico")))
        self.resize(1380, 900)
        self.setMinimumSize(1100, 760)

        # Session state: memory only, gone when the window closes.
        self.exec = ExecutionManager()
        self.cleanup = CleanupRegistry()
        self.cleanup.register("temporary workspace, processes and containers", self.exec.cleanup_all)
        self.project: Optional[ProjectInfo] = None
        self.adapter = None
        self.assessment: Optional[Assessment] = None
        self.stats = {"executed": 0, "passed": 0, "failed": 0, "warnings": 0, "security": 0}
        self.api_requests: list = []      # API Client collection (memory only)
        self.api_env: dict = {}           # API Client variables (memory only)
        self.custom_tests: list = []      # user-written test files (memory only)
        self.load_worker: Optional[ProjectLoadWorker] = None
        self.run_worker: Optional[AssessmentWorker] = None

        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._sidebar())
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.pages = {
            "dashboard": DashboardPage(self), "project": ProjectSelectionPage(self),
            "config": TestingConfigurationPage(self), "progress": TestingProgressPage(self),
            "results": ResultsDashboardPage(self), "report": ReportViewerPage(self),
            "flow": FlowGraphPage(self), "workshop": WorkshopPage(self),
            "api": ApiClientPage(self), "custom": CustomTestsPage(self),
        }
        for key, _ in NAV:
            self.stack.addWidget(self.pages[key])
        self.session_label = QLabel(f"Temporary workspace: {self.exec.temp.root}")
        self.statusBar().addPermanentWidget(self.session_label)
        self.statusBar().showMessage("Ready. Nothing from this session is stored permanently.")
        self.go("dashboard")

        self.env_worker = EnvironmentWorker(self.exec)
        self.env_worker.ready.connect(self.pages["dashboard"].set_environment)
        self.env_worker.start()

    # ------------------------------------------------------------------ navigation
    def _sidebar(self) -> QWidget:
        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(250)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(16, 18, 18, 14)
        layout.setSpacing(5)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(54))
        logo.setToolTip("Cooper, the cat this app is named after")
        brand.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label("COOPER QA", "brand"))
        names.addWidget(label("Cooper Quality Assurance", "tagline"))
        brand.addLayout(names, 1)
        layout.addLayout(brand)
        layout.addSpacing(14)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: dict[str, QPushButton] = {}
        for number, (key, text) in enumerate(NAV):
            if key == TOOLS[0]:
                layout.addWidget(label("TOOLS", "navSection"))
            if key == EXPLORE[0]:
                layout.addWidget(label("EXPLORE", "navSection"))
            btn = QPushButton(text if key == "dashboard" or key in EXPLORE + TOOLS else f"{number}.  {text}")
            btn.setObjectName("nav")
            btn.setCheckable(True)
            btn.setIcon(icons.icon(NAV_ICONS[key], "#d6d0bd", "#000000"))
            btn.setIconSize(QSize(18, 18))
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(NAV_TIPS[key])
            btn.clicked.connect(lambda _=False, k=key: self.go(k))
            self.nav_group.addButton(btn)
            self.nav_buttons[key] = btn
            layout.addWidget(btn)
        layout.addStretch(1)

        self.cat = CatMascot()
        layout.addWidget(self.cat)
        self.cat_says = label(MOOD_IDLE, "catSays", wrap=True)
        self.cat_says.setAlignment(Qt.AlignHCenter)
        self.cat_says.setMinimumHeight(38)
        layout.addWidget(self.cat_says)
        switch = QHBoxLayout()
        switch.setSpacing(0)
        self.mode_buttons = {}
        mode_group = QButtonGroup(self)
        for mode, text, icon_name, name in (("light", "Light", "sun", "segL"), ("dark", "Dark", "moon", "segR")):
            btn = QPushButton(text)
            btn.setObjectName(name)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setIcon(icons.icon(icon_name, "#d6d0bd", "#000000", 16))
            btn.setIconSize(QSize(15, 15))
            btn.setToolTip(f"{text} mode (follows Windows at start-up; not saved)")
            btn.clicked.connect(lambda _=False, m=mode: self.set_theme(m))
            mode_group.addButton(btn)
            self.mode_buttons[mode] = btn
            switch.addWidget(btn, 1)
        layout.addSpacing(6)
        layout.addLayout(switch)
        layout.addSpacing(4)
        note = label("Nothing is stored. Everything is erased when you close the app.", "tagline", wrap=True)
        note.setAlignment(Qt.AlignHCenter)
        layout.addWidget(note)
        self._sync_theme_button()
        return side

    # ------------------------------------------------------------------ light / dark
    def _sync_theme_button(self) -> None:
        self.mode_buttons[theme.MODE].setChecked(True)

    def toggle_theme(self) -> None:
        self.set_theme("light" if theme.is_dark() else "dark")

    def set_theme(self, mode: str) -> None:
        if mode == theme.MODE:
            self._sync_theme_button()
            return
        theme.apply(QApplication.instance(), mode)
        self._sync_theme_button()
        for page in self.pages.values():
            if hasattr(page, "restyle"):
                page.restyle()
            elif hasattr(page, "refresh"):
                page.refresh()
        self.statusBar().showMessage(f"{theme.MODE.title()} mode. This choice is not saved.", 4000)

    def set_mood(self, text: str, state: str = "idle") -> None:
        """What Cooper is up to: a plain-language line under the mascot, plus his pose (idle/busy/happy/sad)."""
        self.cat_says.setText(text)
        self.cat.set_state(state)

    def go(self, key: str) -> None:
        page = self.pages[key]
        if hasattr(page, "refresh"):
            page.refresh()
        self.stack.setCurrentWidget(page)
        self.nav_buttons[key].setChecked(True)

    def is_busy(self) -> bool:
        return bool((self.load_worker and self.load_worker.isRunning()) or (self.run_worker and self.run_worker.isRunning()))

    # ------------------------------------------------------------------ project loading
    def load_project(self, kind: str, source: str) -> None:
        if self.is_busy():
            return
        self.project = self.adapter = None
        self.assessment = None
        page: ProjectSelectionPage = self.pages["project"]
        self.load_worker = ProjectLoadWorker(kind, source, self.exec)
        self.load_worker.status.connect(page.set_status)
        self.load_worker.loaded.connect(self._project_loaded)
        self.load_worker.failed.connect(self._project_failed)
        self.load_worker.start()
        page.set_busy(True, "Preparing...")
        self.set_mood("Cooper is sniffing through your project...", state="busy")
        page.refresh()

    def _project_loaded(self, info: ProjectInfo, adapter) -> None:
        self.project, self.adapter = info, adapter
        page: ProjectSelectionPage = self.pages["project"]
        page.set_busy(False, f"Loaded {info.name}: {info.framework} detected.")
        page.refresh()
        for key in LIVE_PAGES:
            self.pages[key].reset()
        self.statusBar().showMessage(f"Project loaded: {info.name} ({info.framework})", 6000)
        self.set_mood(f"Cooper recognises {info.framework}. Ready to test!", state="happy")

    def _project_failed(self, message: str) -> None:
        page: ProjectSelectionPage = self.pages["project"]
        page.set_busy(False, "")
        page.refresh()
        self.set_mood("Cooper could not open that project.", state="sad")
        QMessageBox.critical(self, "Project could not be loaded", message[:1500])

    # ------------------------------------------------------------------ assessment
    def start_assessment(self, config: RunConfig) -> None:
        if self.is_busy() or not self.project:
            return
        self.assessment = None
        self.run_worker = AssessmentWorker(self.project, self.adapter, config, self.exec)
        progress: TestingProgressPage = self.pages["progress"]
        w = self.run_worker
        for key in LIVE_PAGES:  # the progress table, the flow graph and the workshop all follow the run
            page = self.pages[key]
            page.begin(config.engines)
            w.engine_started.connect(page.engine_started)
            w.engine_finished.connect(page.engine_finished)
        w.log.connect(progress.append)
        w.progress.connect(progress.set_progress)
        w.completed.connect(self._assessment_done)
        w.failed.connect(self._assessment_failed)
        w.start()
        self.go("progress")
        self.statusBar().showMessage("Assessment running...")
        self.set_mood("Cooper is hunting for bugs...", state="busy")

    def cancel_assessment(self) -> None:
        if self.run_worker and self.run_worker.isRunning():
            self.run_worker.cancel()
            self.statusBar().showMessage("Cancelling: stopping subprocesses and containers...")
            self.set_mood("Cooper is stopping the tests...", state="busy")

    def _assessment_done(self, assessment: Assessment) -> None:
        self.assessment = assessment
        for r in assessment.results:
            self.stats["executed"] += len(r.tests)
            self.stats["passed"] += r.count(Status.PASSED)
            self.stats["failed"] += r.count(Status.FAILED)
            self.stats["warnings"] += r.count(Status.WARNING)
            if r.engine_id in SECURITY_ENGINES:
                self.stats["security"] += len(r.findings)
        for key in LIVE_PAGES:
            self.pages[key].finish(assessment.cancelled)
        self.statusBar().showMessage("Assessment cancelled." if assessment.cancelled else
                                     f"Assessment complete. Overall score: {assessment.overall_score}", 10000)
        found = sum(len(r.findings) for r in assessment.results)
        if assessment.cancelled:
            self.set_mood("Stopped. Partial results are ready.")
        elif found:
            self.set_mood(f"Done! Cooper found {found} thing{'s' if found != 1 else ''} to look at.", state="happy")
        else:
            self.set_mood("Purr-fect. Cooper found nothing to fix.", state="happy")
        if not assessment.cancelled:
            self.go("results")

    def _assessment_failed(self, message: str) -> None:
        for key in LIVE_PAGES:
            self.pages[key].finish(False, message)
        self.statusBar().showMessage("Assessment failed.", 8000)
        self.set_mood("Something went wrong. Check the activity log.", state="sad")
        QMessageBox.critical(self, "Assessment failed", message[:1500])

    # ------------------------------------------------------------------ cleanup
    def end_session(self) -> None:
        if self.is_busy():
            QMessageBox.information(self, "Busy", "Cancel the running operation first.")
            return
        answer = QMessageBox.question(self, "End session", "Remove the temporary project copy, all results and "
                                      "session statistics now?\n\nExported reports are not affected.",
                                      QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return
        self.exec.cleanup_run()
        self.exec.discard_project()
        self.project = self.adapter = None
        self.assessment = None
        self.stats = {k: 0 for k in self.stats}
        self.api_requests.clear()
        self.api_env.clear()
        self.custom_tests.clear()
        self.pages["api"].history.clear()
        self.pages["api"].history_list.clear()
        self.pages["api"].current = None
        self.pages["config"].clear_secrets()
        for key in LIVE_PAGES:
            self.pages[key].reset()
        self.go("dashboard")
        self.statusBar().showMessage("Session data cleared.", 6000)
        self.set_mood(MOOD_IDLE)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self.run_worker and self.run_worker.isRunning():
            answer = QMessageBox.question(self, "Assessment running", "An assessment is still running. Cancel it and quit?",
                                          QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.run_worker.cancel()
        self.exec.cancel_running()
        for worker in (self.run_worker, self.load_worker, getattr(self, "env_worker", None)):
            if worker and worker.isRunning():
                worker.wait(15000)
        self.pages["config"].clear_secrets()
        self.project = self.adapter = None
        self.assessment = None
        self.cleanup.run()
        event.accept()
