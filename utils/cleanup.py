"""Ordered teardown of everything a session created."""
from __future__ import annotations

import atexit
from typing import Callable


class CleanupRegistry:
    """Callbacks run in reverse registration order; one failure never blocks the rest."""

    def __init__(self) -> None:
        self._tasks: list[tuple[str, Callable[[], None]]] = []
        self._done = False
        atexit.register(self.run)

    def register(self, label: str, fn: Callable[[], None]) -> None:
        self._tasks.append((label, fn))

    def run(self) -> list[str]:
        if self._done:
            return []
        self._done = True
        report = []
        for label, fn in reversed(self._tasks):
            try:
                fn()
                report.append(f"{label}: done")
            except Exception as exc:  # noqa: BLE001 - cleanup must continue
                report.append(f"{label}: {exc}")
        self._tasks.clear()
        return report
