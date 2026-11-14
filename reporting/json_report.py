"""JSON report. Built in memory; written only where the user explicitly chooses."""
from __future__ import annotations

import json
from typing import Any

from core.models import CATEGORIES, Assessment, Status
from core.result_normalizer import grade

GLOBAL_LIMITATIONS = [
    "Static analysis is heuristic: it can miss issues and can flag code that is safe in context.",
    "Live checks only cover what was reachable at the supplied target URL with the supplied credentials.",
    "Modules marked Not Tested or Inconclusive did not contribute to the scores.",
    "This assessment supports, but does not replace, code review and professional security testing.",
]


def build_report(a: Assessment) -> dict[str, Any]:
    severity = {s.value: n for s, n in a.severity_counts().items()}
    tests = {s.value: n for s, n in a.test_counts().items()}
    recommendations: list[dict[str, str]] = []
    seen = set()
    for result, f in a.all_findings():
        if f.recommendation and f.recommendation not in seen:
            seen.add(f.recommendation)
            recommendations.append({"severity": f.severity.value, "module": result.name, "issue": f.title,
                                    "recommendation": f.recommendation})
    return {
        "tool": "COOPER QA",
        "tagline": "Universal Backend Testing and Quality Assurance Platform",
        "project": {"name": a.project_name, "source": a.project_origin, "framework": a.framework,
                    "language": a.language, "target_url": a.target_url, **a.project_stats},
        "run": {"started": a.started.isoformat(timespec="seconds"),
                "finished": a.finished.isoformat(timespec="seconds") if a.finished else None,
                "duration_seconds": round((a.finished - a.started).total_seconds(), 1) if a.finished else None,
                "cancelled": a.cancelled},
        "overall": {"score": a.overall_score, "grade": grade(a.overall_score)},
        "categories": [{"category": c, "score": a.category_scores.get(c), "grade": grade(a.category_scores.get(c)),
                        "status": a.category_status.get(c, Status.NOT_TESTED).value} for c in CATEGORIES],
        "summary": {"findings_by_severity": severity, "tests_by_status": tests},
        "modules": [{
            "id": r.engine_id, "name": r.name, "category": r.category, "status": (r.status or Status.INCONCLUSIVE).value,
            "score": r.score, "summary": r.summary, "duration_seconds": r.duration_s, "measurements": r.metrics,
            "tests": [{"name": t.name, "status": t.status.value, "detail": t.detail, "duration_ms": round(t.duration_ms, 1)}
                      for t in r.tests],
            "findings": [{"title": f.title, "severity": f.severity.value, "description": f.description,
                          "recommendation": f.recommendation, "file": f.file, "line": f.line, "evidence": f.evidence,
                          "rule": f.rule} for f in r.findings],
            "limitations": r.limitations,
        } for r in a.results],
        "recommendations": recommendations[:60],
        "limitations": GLOBAL_LIMITATIONS + [f"{r.name}: {text}" for r in a.results for text in r.limitations],
    }


def render_json(a: Assessment) -> str:
    return json.dumps(build_report(a), indent=2, ensure_ascii=False, default=str)
