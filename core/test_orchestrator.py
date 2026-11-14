"""Runs the selected engines one after another and assembles the assessment."""
from __future__ import annotations

import threading
from datetime import datetime
from typing import Callable, Optional

from adapters.base_adapter import BaseAdapter
from core.execution_manager import ExecutionManager
from core.models import Assessment, EngineResult, ProjectInfo, RunConfig, Status
from core.result_normalizer import finalize, normalize_result
from engines import all_engines
from engines.base_engine import EngineContext


class OrchestratorEvents:
    """Override the hooks you care about. All calls come from the worker thread."""

    def engine_started(self, engine_id: str, name: str, index: int, total: int) -> None: ...
    def engine_finished(self, result: EngineResult, index: int, total: int) -> None: ...
    def log(self, text: str) -> None: ...
    def progress(self, percent: int) -> None: ...


class TestOrchestrator:
    __test__ = False

    def __init__(self, project: ProjectInfo, adapter: BaseAdapter, config: RunConfig,
                 exec_manager: ExecutionManager, events: Optional[OrchestratorEvents] = None) -> None:
        self.project = project
        self.adapter = adapter
        self.config = config
        self.exec = exec_manager
        self.events = events or OrchestratorEvents()
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()
        self.exec.cancel_running()

    def run(self) -> Assessment:
        self.exec.reset_cancel()
        assessment = Assessment(
            project_name=self.project.name, project_origin=self.project.origin,
            framework=self.project.framework, language=self.project.language,
            started=datetime.now(), target_url=self.config.target_url,
            project_stats={
                "Files": self.project.file_count,
                "Lines of code": self.project.loc,
                "Dependencies": len(self.project.dependencies),
                "Endpoints discovered": len(self.project.endpoints),
                "Test files": len(self.project.test_files),
            },
        )
        engines = all_engines()
        selected = [e for e in engines if e.id in self.config.engines]
        shared: dict = {}
        done = 0
        try:
            for engine in engines:
                if engine.id not in self.config.engines:
                    skipped = EngineResult(engine.id, engine.name, engine.category)
                    skipped.not_tested("Module was not selected for this assessment.")
                    assessment.results.append(skipped)
                    continue
                if self._cancel.is_set():
                    cancelled = EngineResult(engine.id, engine.name, engine.category)
                    cancelled.not_tested("Assessment was cancelled before this module ran.")
                    assessment.results.append(cancelled)
                    continue
                index = done + 1
                self.events.engine_started(engine.id, engine.name, index, len(selected))
                base = int(100 * done / max(1, len(selected)))
                span = 100 / max(1, len(selected))

                def progress(pct: int, _base: int = base, _span: float = span) -> None:
                    self.events.progress(int(_base + _span * max(0, min(100, pct)) / 100))

                ctx = EngineContext(
                    project=self.project, adapter=self.adapter, config=self.config, exec=self.exec,
                    log=self.events.log, progress=progress, is_cancelled=self._cancel.is_set, shared=shared,
                )
                result = normalize_result(engine.execute(ctx))
                assessment.results.append(result)
                done += 1
                self.events.engine_finished(result, index, len(selected))
                self.events.progress(int(100 * done / max(1, len(selected))))
        finally:
            assessment.cancelled = self._cancel.is_set()
            assessment.finished = datetime.now()
            for value in shared.values():  # close HTTP clients, drop tokens
                close: Optional[Callable] = getattr(value, "close", None)
                if callable(close):
                    try:
                        close()
                    except Exception:  # noqa: BLE001
                        pass
            shared.clear()
            self.exec.cleanup_run()
        for r in assessment.results:
            if r.status is None:
                r.status = Status.INCONCLUSIVE
        return finalize(assessment)
