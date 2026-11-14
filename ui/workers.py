"""Background workers. All long-running work happens off the GUI thread and reports through signals."""
from __future__ import annotations

import importlib.util
import shutil
from typing import Optional

from PyQt5.QtCore import QThread, pyqtSignal

from adapters.base_adapter import BaseAdapter
from core.execution_manager import ExecutionManager
from core.models import EngineResult, ProjectInfo, RunConfig
from core.project_detector import load_project
from core.project_scanner import scan_project
from core.test_orchestrator import OrchestratorEvents, TestOrchestrator
from utils.security import redact


class ProjectLoadWorker(QThread):
    loaded = pyqtSignal(object, object)   # ProjectInfo, BaseAdapter
    failed = pyqtSignal(str)
    status = pyqtSignal(str)

    def __init__(self, kind: str, source: str, exec_manager: ExecutionManager) -> None:
        super().__init__()
        self.kind, self.source, self.exec = kind, source, exec_manager

    def run(self) -> None:
        try:
            self.exec.reset_cancel()
            if self.kind == "dir":
                self.status.emit("Copying the project into a temporary workspace...")
                root = self.exec.prepare_from_directory(self.source)
            elif self.kind == "zip":
                self.status.emit("Extracting the archive into a temporary workspace...")
                root = self.exec.prepare_from_zip(self.source)
            else:
                self.status.emit("Cloning the repository into a temporary workspace...")
                root = self.exec.prepare_from_git(self.source, on_line=lambda line: self.status.emit(redact(line)[:120]))
            self.status.emit("Scanning files and detecting the framework...")
            info, adapter = load_project(scan_project(root), self.source)
            self.loaded.emit(info, adapter)
        except Exception as exc:  # noqa: BLE001 - surfaced to the user
            self.exec.discard_project()
            self.failed.emit(redact(str(exc)) or type(exc).__name__)


class AssessmentWorker(QThread):
    engine_started = pyqtSignal(str, str, int, int)
    engine_finished = pyqtSignal(object, int, int)
    log = pyqtSignal(str)
    progress = pyqtSignal(int)
    completed = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, project: ProjectInfo, adapter: BaseAdapter, config: RunConfig, exec_manager: ExecutionManager) -> None:
        super().__init__()
        worker = self

        class Events(OrchestratorEvents):
            def engine_started(self, engine_id: str, name: str, index: int, total: int) -> None:
                worker.engine_started.emit(engine_id, name, index, total)

            def engine_finished(self, result: EngineResult, index: int, total: int) -> None:
                worker.engine_finished.emit(result, index, total)

            def log(self, text: str) -> None:
                worker.log.emit(text)

            def progress(self, percent: int) -> None:
                worker.progress.emit(percent)

        self.config = config
        self.orchestrator: Optional[TestOrchestrator] = TestOrchestrator(project, adapter, config, exec_manager, Events())

    def cancel(self) -> None:
        if self.orchestrator:
            self.orchestrator.cancel()

    def run(self) -> None:
        try:
            self.completed.emit(self.orchestrator.run())
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(redact(repr(exc)))
        finally:
            self.config.wipe_secrets()  # credentials never outlive the run


class EnvironmentWorker(QThread):
    """Detects which optional tools are available so the dashboard can explain what will run."""
    ready = pyqtSignal(list)

    def __init__(self, exec_manager: ExecutionManager) -> None:
        super().__init__()
        self.exec = exec_manager

    def run(self) -> None:
        rows = []
        ok, message = self.exec.docker_available(refresh=True)
        rows.append(("Docker (isolated test execution)", ok, message))
        for name, purpose in (("git", "Git (repository import)"), ("node", "Node.js (JavaScript syntax checks)"),
                              ("php", "PHP (PHP syntax checks)"), ("semgrep", "Semgrep (extra static analysis)")):
            found = shutil.which(name) is not None
            rows.append((purpose, found, "Available" if found else "Not installed - related checks are skipped"))
        for module, purpose in (("bandit", "Bandit (Python security linting)"), ("psutil", "psutil (resource monitoring)"),
                                ("yaml", "PyYAML (YAML validation, OpenAPI YAML)")):
            found = importlib.util.find_spec(module) is not None
            rows.append((purpose, found, "Available" if found else "Not installed - related checks are skipped"))
        drivers = [n for n, m in (("PostgreSQL", "psycopg2"), ("MySQL", "pymysql"), ("MongoDB", "pymongo"),
                                  ("SQL Server", "pymssql"), ("Redis", "redis")) if importlib.util.find_spec(m)]
        rows.append(("Database drivers", bool(drivers), ", ".join(drivers + ["SQLite"])))
        self.ready.emit(rows)
