"""Chooses the framework adapter that best explains a scanned project."""
from __future__ import annotations

from adapters import all_adapters
from adapters.base_adapter import BaseAdapter
from core.models import ProjectInfo
from core.project_scanner import ProjectFiles


def detect(fs: ProjectFiles) -> tuple[BaseAdapter, float, list[tuple[str, float]]]:
    scored: list[tuple[float, BaseAdapter]] = []
    for adapter in all_adapters():
        try:
            confidence = float(adapter.detect(fs))
        except Exception:  # noqa: BLE001 - a broken adapter must not block detection
            confidence = 0.0
        scored.append((confidence, adapter))
    scored.sort(key=lambda s: s[0], reverse=True)
    best_conf, best = scored[0]
    ranking = [(a.name, round(c, 2)) for c, a in scored if c > 0]
    return best, best_conf, ranking


def load_project(fs: ProjectFiles, origin: str) -> tuple[ProjectInfo, BaseAdapter]:
    adapter, confidence, ranking = detect(fs)
    info = adapter.describe(fs, origin, confidence, ranking)
    return info, adapter
