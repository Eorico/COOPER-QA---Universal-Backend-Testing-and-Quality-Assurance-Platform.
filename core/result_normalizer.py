"""Turns raw engine output into comparable statuses and 0-100 scores."""
from __future__ import annotations

import math

from core.models import CATEGORIES, Assessment, EngineResult, Severity, Status

_WEIGHT = {Severity.CRITICAL: 30, Severity.HIGH: 15, Severity.MEDIUM: 6, Severity.LOW: 2, Severity.INFO: 0}
_STATUS_RANK = [Status.FAILED, Status.WARNING, Status.INCONCLUSIVE, Status.PASSED, Status.NOT_TESTED]


def normalize_result(result: EngineResult) -> EngineResult:
    for f in result.findings:  # tidy text coming from tools and regex captures
        f.title = " ".join(f.title.split())[:160]
        f.evidence = f.evidence.strip()[:600]
    if result.status == Status.NOT_TESTED:
        result.score = None
        return result

    scored = [t for t in result.tests if t.status in (Status.PASSED, Status.FAILED, Status.WARNING)]
    if result.score is None and (scored or result.findings or result.status is None):
        if scored:
            good = sum(1.0 if t.status == Status.PASSED else 0.5 if t.status == Status.WARNING else 0.0 for t in scored)
            base = 100.0 * good / len(scored)
        else:
            base = 100.0
        raw = sum(_WEIGHT[f.severity] for f in result.findings)
        penalty = 1.0 - math.exp(-raw / 60.0)  # diminishing returns: many low findings never reach zero
        result.score = round(max(0.0, base * (1.0 - penalty)), 1)

    if result.status == Status.INCONCLUSIVE:
        result.score = None  # a partial run must not look like a measured result
        return result

    high = any(f.severity in (Severity.CRITICAL, Severity.HIGH) for f in result.findings)
    failed = any(t.status == Status.FAILED for t in result.tests)
    soft = any(f.severity in (Severity.MEDIUM, Severity.LOW) for f in result.findings) or any(
        t.status == Status.WARNING for t in result.tests)
    if high or failed:
        result.status = Status.FAILED
    elif soft:
        result.status = Status.WARNING
    else:
        result.status = Status.PASSED
    if not result.summary:
        result.summary = default_summary(result)
    return result


def default_summary(result: EngineResult) -> str:
    parts = []
    if result.tests:
        parts.append(f"{result.count(Status.PASSED)} of {len(result.tests)} checks passed")
    if result.findings:
        parts.append(f"{len(result.findings)} finding{'s' if len(result.findings) != 1 else ''}")
    return ", ".join(parts) + "." if parts else "No issues detected."


def finalize(assessment: Assessment) -> Assessment:
    for category in CATEGORIES:
        members = [r for r in assessment.results if r.category == category]
        scores = [r.score for r in members if r.score is not None]
        assessment.category_scores[category] = round(sum(scores) / len(scores), 1) if scores else None
        statuses = [r.status or Status.NOT_TESTED for r in members] or [Status.NOT_TESTED]
        assessment.category_status[category] = min(statuses, key=_STATUS_RANK.index)
    valid = [s for s in assessment.category_scores.values() if s is not None]
    assessment.overall_score = round(sum(valid) / len(valid), 1) if valid else None
    return assessment


def grade(score: float | None) -> str:
    if score is None:
        return "-"
    for limit, letter in ((90, "A"), (80, "B"), (70, "C"), (60, "D")):
        if score >= limit:
            return letter
    return "F"
