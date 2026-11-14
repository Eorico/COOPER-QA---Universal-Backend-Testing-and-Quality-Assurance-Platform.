"""Framework adapter contract.

An adapter translates one framework into the vocabulary the testing engines understand:
dependencies, configuration, layers, endpoints, a containerised test plan and
framework-specific validation findings. Engines never import a concrete adapter, so adding a
framework means adding one adapter and registering it in ``adapters/__init__.py``.
"""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Optional

from core.models import LAYERS, Dependency, Endpoint, Finding, ProjectInfo, Severity, TestPlan
from core.project_scanner import ProjectFiles, file_ext

DEFAULT_LAYER_PATTERNS: dict[str, str] = {
    "controllers": r"controller|/routes?/|/routers?/|/routes?\.|/routers?\.|/views?(/|\.py$)|/handlers?/|/endpoints?/|/api/",
    "services": r"service|/use_?cases?/|/business/",
    "repositories": r"repositor|/dao/|dao\.|/crud(/|\.)",
    "models": r"/models?(/|\.)|[_.\-]model\.|model\.(java|cs|php|kt)$",
    "entities": r"/entit(y|ies)(/|\.)|[_.\-]entity\.|entity\.(java|cs|php|kt)$",
    "dtos": r"dto|/schemas?(/|\.)|serializer|/requests?/|viewmodel|/payloads?/",
    "middleware": r"middleware|/filters?/|interceptor|/guards?/|/pipes?/",
    "configuration": r"/config|settings|appsettings|application[^/]*\.(ya?ml|properties)$|(^|/)\.env|startup\.cs$|program\.cs$",
    "database": r"/database/|/db(/|\.)|database\.|migration|dbcontext|/prisma/|/persistence/|datasource|/connection",
    "authentication": r"auth|security|jwt|passport|identity|login|token",
}

CONFIG_FILE_PATTERN = (
    r"(^|/)(\.env[^/]*|application[^/]*\.(properties|ya?ml)|appsettings[^/]*\.json|settings[^/]*\.py|"
    r"config/[^/]+\.(php|js|ts|json|ya?ml|py)|[^/]*config[^/]*\.(js|ts|json|ya?ml)|docker-compose[^/]*\.ya?ml|"
    r"web\.config|ormconfig\.(json|js|ts)|database\.(yml|php|js|ts)|launchsettings\.json|alembic\.ini|knexfile\.(js|ts))$"
)

_DB_URL = re.compile(
    r"(?:jdbc:)?(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|rediss|sqlserver|mssql|oracle|sqlite)"
    r"(?:\+\w+)?:(?://|thin:@)[^\s\"'`<>]+", re.I)
_ADO = re.compile(r"(?:Server|Data Source|Host)\s*=\s*[^;\"'\n]+;[^\"'\n]*(?:Database|Initial Catalog|Password|Pwd|Uid|User Id)"
                  r"\s*=[^\"'\n]*", re.I)

_PARAM = re.compile(r"\{[^}/]+\}|:[A-Za-z_]\w*\??|<[^>/]+>|\[[^\]/]+\]|\(\?P<[^>]+>[^)]*\)")


def join_path(*parts: str) -> str:
    cleaned = [p.strip().strip("/") for p in parts if p and p.strip().strip("/")]
    return "/" + "/".join(cleaned)


def normalize_path(path: str) -> str:
    """Canonical form for comparing routes from different sources."""
    path = _PARAM.sub("{}", path.split("?")[0])
    path = re.sub(r"/+", "/", path).rstrip("/") or "/"
    return path.lower()


def sample_path(path: str, value: str = "1") -> str:
    return _PARAM.sub(value, path)


def has_params(path: str) -> bool:
    return bool(_PARAM.search(path))


def line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def window(text: str, pos: int, before: int = 6, after: int = 2) -> str:
    """The lines around a match - used to look for auth decorators near a route."""
    start = pos
    for _ in range(before + 1):
        start = text.rfind("\n", 0, max(start, 0))
        if start <= 0:
            start = 0
            break
    end = pos
    for _ in range(after + 1):
        nxt = text.find("\n", end + 1)
        if nxt == -1:
            end = len(text)
            break
        end = nxt
    return text[start:end]


def decl_block(text: str, start: int, end: int) -> str:
    """The annotations/decorators and signature of one handler: from the previous brace to its body."""
    begin = max(text.rfind("}", 0, start), text.rfind("{", 0, start), text.rfind(";", 0, start)) + 1
    stop = text.find("{", end)
    return text[begin: stop if stop != -1 else end + 300]


def finding(rule: str, severity: Severity, title: str, description: str, recommendation: str,
            file: str = "", line: int = 0, evidence: str = "") -> Finding:
    return Finding(title, severity, description, recommendation, file, line, evidence, rule)


class BaseAdapter(ABC):
    id = "base"
    name = "Unknown"
    language = "Unknown"
    source_exts: tuple[str, ...] = ()
    test_path_pattern = r"(^|/)(tests?|__tests__|spec|specs)/|(^|/)test_[^/]+$|[_.\-](test|spec)\.[a-z]+$|tests?\.[a-z]+$"
    layer_patterns: dict[str, str] = {}
    # Regex that marks a route as protected when found close to its declaration.
    auth_marker: Optional[str] = None

    # ------------------------------------------------------------------ detection
    @abstractmethod
    def detect(self, fs: ProjectFiles) -> float:
        """Confidence from 0.0 to 1.0 that this adapter matches the project."""

    # ------------------------------------------------------------------ structure
    def is_test_file(self, rel: str) -> bool:
        return bool(re.search(self.test_path_pattern, rel, re.I))

    def source_files(self, fs: ProjectFiles) -> list[str]:
        return [f for f in fs.with_ext(*self.source_exts) if not self.is_test_file(f) and fs.sizes.get(f, 0) > 0]

    def classify_layers(self, fs: ProjectFiles) -> dict[str, list[str]]:
        patterns = {**DEFAULT_LAYER_PATTERNS, **self.layer_patterns}
        compiled = {layer: re.compile(patterns[layer], re.I) for layer in LAYERS}
        config_rx = re.compile(CONFIG_FILE_PATTERN, re.I)
        layers: dict[str, list[str]] = {layer: [] for layer in LAYERS}
        sources = set(self.source_files(fs))
        for rel in fs.files:
            probe = "/" + rel
            if rel in sources:
                for layer, rx in compiled.items():
                    if rx.search(probe):
                        layers[layer].append(rel)
            elif config_rx.search(rel):
                layers["configuration"].append(rel)
        return layers

    # ------------------------------------------------------------------ dependencies / configuration
    def dependencies(self, fs: ProjectFiles) -> list[Dependency]:
        return []

    def config_files(self, fs: ProjectFiles) -> list[str]:
        return fs.matching(CONFIG_FILE_PATTERN)

    def extract_config(self, fs: ProjectFiles) -> dict:
        """Standardised configuration facts. Values stay in memory and are redacted before display."""
        connections: list[tuple[str, int, str]] = []
        files = self.config_files(fs)
        pool = list(dict.fromkeys(files + [f for f in self.source_files(fs)]))
        for rx in (_DB_URL, _ADO):
            for rel, line_no, line in fs.grep(rx, files=pool, limit=60):
                m = rx.search(line)
                if m and "${" not in m.group(0) and "{{" not in m.group(0):
                    connections.append((rel, line_no, m.group(0).rstrip(",;)")))
        return {"db_connections": connections, "config_files": files}

    # ------------------------------------------------------------------ endpoints
    def discover_endpoints(self, fs: ProjectFiles) -> list[Endpoint]:
        return []

    def is_protected(self, text: str, pos: int, before: int = 6, after: int = 2) -> Optional[bool]:
        if not self.auth_marker:
            return None
        return bool(re.search(self.auth_marker, window(text, pos, before, after), re.I))

    # ------------------------------------------------------------------ execution / validation
    def test_plan(self, fs: ProjectFiles) -> Optional[TestPlan]:
        return None

    def validate(self, fs: ProjectFiles) -> list[Finding]:
        """Framework-specific findings. ``rule`` is prefixed with the topic an engine consumes:
        ``config.``, ``security.``, ``auth.``, ``db.`` or ``layer.``."""
        return []

    # ------------------------------------------------------------------ summary
    def detect_language(self, fs: ProjectFiles) -> str:
        return self.language

    def describe(self, fs: ProjectFiles, origin: str, confidence: float,
                 ranking: list[tuple[str, float]]) -> ProjectInfo:
        def safe(fn, default):
            try:
                return fn(fs)
            except Exception:  # noqa: BLE001 - malformed project files must not break loading
                return default

        endpoints = safe(self.discover_endpoints, [])
        seen: set[tuple[str, str]] = set()
        unique = []
        for e in endpoints:
            key = (e.method, normalize_path(e.path))
            if key not in seen:
                seen.add(key)
                unique.append(e)
        return ProjectInfo(
            name=fs.root.name, origin=origin, root=fs.root, framework=self.name,
            language=self.detect_language(fs), adapter_id=self.id, confidence=confidence, fs=fs,
            ranking=ranking, dependencies=safe(self.dependencies, []), config_files=safe(self.config_files, []),
            layers=safe(self.classify_layers, {layer: [] for layer in LAYERS}), endpoints=unique,
            test_files=[f for f in fs.files if self.is_test_file(f) and file_ext(f) in self.source_exts],
        )
