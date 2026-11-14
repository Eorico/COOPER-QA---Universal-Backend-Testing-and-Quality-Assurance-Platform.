"""Parsers for the test and coverage formats the supported toolchains emit."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from core.models import Status, TestCase


def _strip_ns(root: ET.Element) -> ET.Element:
    for el in root.iter():
        if "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def parse_junit(path: Path) -> list[TestCase]:
    try:
        root = _strip_ns(ET.parse(path).getroot())
    except (ET.ParseError, OSError):
        return []
    cases = []
    for case in root.iter("testcase"):
        name = f"{case.get('classname', '')}::{case.get('name', '')}".strip(":")
        failure = case.find("failure") if case.find("failure") is not None else case.find("error")
        try:
            ms = float(case.get("time") or 0) * 1000
        except ValueError:
            ms = 0.0
        if failure is not None:
            detail = (failure.get("message") or failure.text or "").strip()[:600]
            cases.append(TestCase(name, Status.FAILED, detail, ms))
        elif case.find("skipped") is not None:
            cases.append(TestCase(name, Status.NOT_TESTED, "Skipped", ms))
        else:
            cases.append(TestCase(name, Status.PASSED, "", ms))
    return cases


def parse_trx(path: Path) -> list[TestCase]:
    try:
        root = _strip_ns(ET.parse(path).getroot())
    except (ET.ParseError, OSError):
        return []
    cases = []
    for r in root.iter("UnitTestResult"):
        outcome = (r.get("outcome") or "").lower()
        status = Status.PASSED if outcome == "passed" else Status.FAILED if outcome == "failed" else Status.NOT_TESTED
        msg = r.find(".//Message")
        cases.append(TestCase(r.get("testName", "?"), status, (msg.text or "").strip()[:600] if msg is not None else ""))
    return cases


def parse_jest(path: Path) -> list[TestCase]:
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return []
    cases = []
    for suite in data.get("testResults", []):
        file = str(suite.get("name", "")).replace("\\", "/").rsplit("/", 1)[-1]
        for a in suite.get("assertionResults", []):
            status = {"passed": Status.PASSED, "failed": Status.FAILED}.get(a.get("status"), Status.NOT_TESTED)
            detail = re.sub(r"\x1b\[[0-9;]*m", "", "\n".join(a.get("failureMessages") or []))[:600]
            cases.append(TestCase(f"{file}::{a.get('fullName', a.get('title', '?'))}", status, detail,
                                  float(a.get("duration") or 0)))
        if suite.get("status") == "failed" and not suite.get("assertionResults"):
            cases.append(TestCase(f"{file} (suite failed to run)", Status.FAILED,
                                  re.sub(r"\x1b\[[0-9;]*m", "", str(suite.get("message", "")))[:600]))
    return cases


def parse_coverage(path: Path) -> tuple[float | None, dict[str, float]]:
    """Cobertura (coverage.py, coverlet, jest) or JaCoCo XML -> (overall %, per-file %)."""
    try:
        root = _strip_ns(ET.parse(path).getroot())
    except (ET.ParseError, OSError):
        return None, {}
    files: dict[str, float] = {}
    if root.tag == "coverage" and root.get("line-rate") is not None:
        for cls in root.iter("class"):
            try:
                files[cls.get("filename", "?").replace("\\", "/")] = round(float(cls.get("line-rate", 0)) * 100, 1)
            except ValueError:
                continue
        try:
            return round(float(root.get("line-rate")) * 100, 1), files
        except ValueError:
            return None, files
    if root.tag == "report":  # JaCoCo
        total = None
        for counter in root.findall("counter"):
            if counter.get("type") == "LINE":
                missed, covered = int(counter.get("missed", 0)), int(counter.get("covered", 0))
                total = round(100 * covered / max(1, missed + covered), 1)
        for pkg in root.iter("package"):
            for src in pkg.findall("sourcefile"):
                for counter in src.findall("counter"):
                    if counter.get("type") == "LINE":
                        missed, covered = int(counter.get("missed", 0)), int(counter.get("covered", 0))
                        files[f"{pkg.get('name', '')}/{src.get('name', '')}"] = round(100 * covered / max(1, missed + covered), 1)
        return total, files
    return None, {}


_SUMMARIES = [
    (r"=+ (?:(\d+) failed)?,? ?(?:(\d+) passed)?[^=\n]* in [\d.]+s", "pytest"),
    (r"Tests:\s+(?:(\d+) failed, )?(?:\d+ skipped, )?(?:(\d+) passed, )?(\d+) total", "jest"),
    (r"Tests run: (\d+), Failures: (\d+), Errors: (\d+)", "maven"),
    (r"Ran (\d+) tests? in", "unittest"),
    (r"(\d+) passing", "mocha"),
    (r"Failed:\s+(\d+), Passed:\s+(\d+)", "dotnet"),
    (r"OK \((\d+) tests?", "phpunit-ok"),
    (r"Tests: (\d+), Assertions: \d+(?:, Errors: (\d+))?(?:, Failures: (\d+))?", "phpunit"),
]


def parse_text_summary(output: str) -> tuple[int, int] | None:
    """Last-resort (passed, failed) counts scraped from runner output."""
    output = re.sub(r"\x1b\[[0-9;]*m", "", output)
    for pattern, kind in _SUMMARIES:
        matches = list(re.finditer(pattern, output))
        if not matches:
            continue
        m = matches[-1]
        g = [int(x) if x else 0 for x in m.groups()]
        if kind == "pytest":
            if not (g[0] or g[1]):
                continue
            return g[1], g[0]
        if kind == "jest":
            return g[1], g[0]
        if kind == "maven":
            total = sum(int(x.group(1)) for x in matches[-1:])
            bad = g[1] + g[2]
            return total - bad, bad
        if kind == "unittest":
            f = re.search(r"FAILED \((?:failures=(\d+))?,? ?(?:errors=(\d+))?", output)
            bad = sum(int(x) for x in f.groups() if x) if f else 0
            return g[0] - bad, bad
        if kind == "mocha":
            f = re.search(r"(\d+) failing", output)
            return g[0], int(f.group(1)) if f else 0
        if kind == "dotnet":
            return g[1], g[0]
        if kind == "phpunit-ok":
            return g[0], 0
        if kind == "phpunit":
            bad = g[1] + g[2]
            return g[0] - bad, bad
    return None
