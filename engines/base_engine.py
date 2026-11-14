"""Engine contract. Engines only ever talk to the adapter interface, never a concrete framework."""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable

from adapters.base_adapter import BaseAdapter
from core.execution_manager import ExecutionManager
from core.models import EngineResult, Endpoint, ProjectInfo, RunConfig
from core.project_scanner import ProjectFiles
from utils.security import redact


class Cancelled(Exception):
    pass


@dataclass
class EngineContext:
    project: ProjectInfo
    adapter: BaseAdapter
    config: RunConfig
    exec: ExecutionManager
    log: Callable[[str], None]
    progress: Callable[[int], None]
    is_cancelled: Callable[[], bool]
    shared: dict[str, Any] = field(default_factory=dict)

    @property
    def fs(self) -> ProjectFiles:
        return self.project.fs

    @property
    def endpoints(self) -> list[Endpoint]:
        return self.project.endpoints

    def check(self) -> None:
        if self.is_cancelled():
            raise Cancelled()

    def adapter_findings(self, topic: str):
        """Framework-specific findings from the adapter, filtered by rule prefix (computed once)."""
        if "_adapter_findings" not in self.shared:
            try:
                self.shared["_adapter_findings"] = self.adapter.validate(self.fs)
            except Exception as exc:  # noqa: BLE001
                self.log(f"Adapter validation failed: {exc}")
                self.shared["_adapter_findings"] = []
        return [f for f in self.shared["_adapter_findings"] if f.rule.startswith(topic + ".")]


class BaseEngine(ABC):
    id = ""
    name = ""
    category = ""
    description = ""
    needs_target = False  # True when the module is only meaningful against a running instance

    def execute(self, ctx: EngineContext) -> EngineResult:
        result = EngineResult(self.id, self.name, self.category)
        started = time.monotonic()
        try:
            self.run(ctx, result)
        except Cancelled:
            if result.tests or result.findings:
                result.inconclusive("Cancelled before the module finished; partial results shown.")
            else:
                result.not_tested("Cancelled before the module finished.")
        except Exception as exc:  # noqa: BLE001 - one engine failing must not end the assessment
            ctx.log(f"[{self.name}] internal error: {exc!r}")
            result.inconclusive(f"The module stopped early because of an internal error: {redact(str(exc))[:300]}")
        result.duration_s = round(time.monotonic() - started, 2)
        return result

    @abstractmethod
    def run(self, ctx: EngineContext, result: EngineResult) -> None: ...
