"""Shared in-memory data model. Nothing here is ever persisted by the application."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Optional


class Status(str, Enum):
    PASSED = "Passed"
    FAILED = "Failed"
    WARNING = "Warning"
    NOT_TESTED = "Not Tested"
    INCONCLUSIVE = "Inconclusive"


class Severity(str, Enum):
    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"
    INFO = "Info"


SEVERITY_ORDER = [Severity.CRITICAL, Severity.HIGH, Severity.MEDIUM, Severity.LOW, Severity.INFO]

CATEGORIES = [
    "Security",
    "Vulnerabilities",
    "Unit Testing",
    "Functional Testing",
    "API Reliability",
    "Authentication",
    "Database Connectivity",
    "Layer Quality",
    "Performance",
    "CRUD Lifecycle",
    "Business Workflows",
    "Data Consistency",
    "Custom Tests",
]

LAYERS = [
    "controllers",
    "services",
    "repositories",
    "models",
    "entities",
    "dtos",
    "middleware",
    "configuration",
    "database",
    "authentication",
]


@dataclass
class Finding:
    title: str
    severity: Severity
    description: str = ""
    recommendation: str = ""
    file: str = ""
    line: int = 0
    evidence: str = ""
    rule: str = ""

    @property
    def location(self) -> str:
        if not self.file:
            return ""
        return f"{self.file}:{self.line}" if self.line else self.file


@dataclass
class TestCase:
    __test__ = False  # not a pytest class

    name: str
    status: Status
    detail: str = ""
    duration_ms: float = 0.0
    # Structured context for failure diagnosis: endpoint, assertion, expected, actual, status_code, body
    context: dict = field(default_factory=dict)


@dataclass
class EngineResult:
    engine_id: str
    name: str
    category: str
    status: Optional[Status] = None  # None until the normalizer decides
    score: Optional[float] = None
    summary: str = ""
    findings: list[Finding] = field(default_factory=list)
    tests: list[TestCase] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    limitations: list[str] = field(default_factory=list)
    duration_s: float = 0.0

    def add(self, severity: Severity, title: str, description: str = "", recommendation: str = "",
            file: str = "", line: int = 0, evidence: str = "", rule: str = "") -> Finding:
        f = Finding(title, severity, description, recommendation, file, line, evidence, rule)
        self.findings.append(f)
        return f

    def test(self, name: str, status: "Status | bool", detail: str = "", duration_ms: float = 0.0,
             **context: Any) -> TestCase:
        if isinstance(status, bool):
            status = Status.PASSED if status else Status.FAILED
        t = TestCase(name, status, detail, duration_ms, {k: v for k, v in context.items() if v not in (None, "")})
        self.tests.append(t)
        return t

    def not_tested(self, reason: str) -> None:
        self.status = Status.NOT_TESTED
        self.summary = reason

    def inconclusive(self, reason: str) -> None:
        self.status = Status.INCONCLUSIVE
        self.summary = reason

    def limit(self, text: str) -> None:
        if text not in self.limitations:
            self.limitations.append(text)

    def count(self, status: Status) -> int:
        return sum(1 for t in self.tests if t.status == status)

    def severity_count(self, severity: Severity) -> int:
        return sum(1 for f in self.findings if f.severity == severity)


@dataclass
class Dependency:
    name: str
    version: str = ""
    ecosystem: str = ""
    source: str = ""


@dataclass
class Endpoint:
    method: str
    path: str
    file: str = ""
    line: int = 0
    protected: Optional[bool] = None  # None = unknown
    source: str = "code"


@dataclass
class TestPlan:
    """How an adapter wants its unit tests run inside an isolated container."""
    __test__ = False

    image: str
    install_cmd: str
    test_cmd: str
    env: dict[str, str] = field(default_factory=dict)
    junit_globs: list[str] = field(default_factory=list)      # relative to the project copy
    coverage_globs: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class ProjectInfo:
    name: str
    origin: str
    root: Path
    framework: str
    language: str
    adapter_id: str
    confidence: float
    fs: Any  # core.project_scanner.ProjectFiles
    ranking: list[tuple[str, float]] = field(default_factory=list)
    dependencies: list[Dependency] = field(default_factory=list)
    config_files: list[str] = field(default_factory=list)
    layers: dict[str, list[str]] = field(default_factory=dict)
    endpoints: list[Endpoint] = field(default_factory=list)
    test_files: list[str] = field(default_factory=list)

    @property
    def file_count(self) -> int:
        return len(self.fs.files)

    @property
    def total_size(self) -> int:
        return self.fs.total_size

    @property
    def loc(self) -> int:
        return self.fs.loc


@dataclass
class RunConfig:
    engines: list[str] = field(default_factory=list)
    target_url: str = ""
    verify_tls: bool = True
    request_timeout: float = 10.0
    db_url: str = ""
    pentest_authorized: bool = False
    auth_login_path: str = ""
    auth_username: str = ""
    auth_password: str = ""
    auth_token: str = ""
    perf_users: int = 10
    perf_duration: int = 10
    use_docker: bool = True
    allow_network_install: bool = True
    online_lookup: bool = True
    run_zap: bool = False
    # Write tests (CRUD, workflows, data consistency) only run with this explicit confirmation, and only touch
    # records COOPER QA created itself during the run.
    allow_writes: bool = False
    low_username: str = ""          # second, low-privilege test account for role checks
    low_password: str = ""
    expired_token: str = ""         # optional expired token to confirm expiry is enforced
    custom_api: list = field(default_factory=list)    # core.http_client.ApiRequest marked for the assessment
    custom_code: list = field(default_factory=list)   # core.custom_tests.CustomCodeTest that passed validation
    custom_env: dict = field(default_factory=dict)    # API Client variables for the custom API checks

    def wipe_secrets(self) -> None:
        self.db_url = ""
        self.auth_username = ""
        self.auth_password = ""
        self.auth_token = ""
        self.low_username = ""
        self.low_password = ""
        self.expired_token = ""


@dataclass
class Assessment:
    project_name: str
    project_origin: str
    framework: str
    language: str
    started: datetime
    finished: Optional[datetime] = None
    results: list[EngineResult] = field(default_factory=list)
    category_scores: dict[str, Optional[float]] = field(default_factory=dict)
    category_status: dict[str, Status] = field(default_factory=dict)
    overall_score: Optional[float] = None
    cancelled: bool = False
    target_url: str = ""
    project_stats: dict[str, Any] = field(default_factory=dict)

    def all_findings(self) -> list[tuple[EngineResult, Finding]]:
        out = [(r, f) for r in self.results for f in r.findings]
        out.sort(key=lambda rf: SEVERITY_ORDER.index(rf[1].severity))
        return out

    def severity_counts(self) -> dict[Severity, int]:
        counts = {s: 0 for s in SEVERITY_ORDER}
        for r in self.results:
            for f in r.findings:
                counts[f.severity] += 1
        return counts

    def test_counts(self) -> dict[Status, int]:
        counts = {s: 0 for s in Status}
        for r in self.results:
            for t in r.tests:
                counts[t.status] += 1
        return counts
