from __future__ import annotations

import re

from adapters.base_adapter import BaseAdapter, finding, join_path, line_of
from adapters.manifests import has_dep, python_deps
from core.models import Endpoint, Severity, TestPlan

_ROUTE = re.compile(r"@(\w+)\.(get|post|put|delete|patch)\(\s*[\"']([^\"']*)[\"']")
_PREFIX = re.compile(r"(\w+)\s*=\s*APIRouter\((?:[^()]|\([^()]*\))*?prefix\s*=\s*[\"']([^\"']*)[\"']", re.S)
_INCLUDE = re.compile(r"include_router\(\s*([\w.]+)((?:[^()]|\([^()]*\))*)\)", re.S)
_AUTH = r"Depends\(\s*[\w.]*(auth|current|token|oauth|verify|require|permission|login|jwt|api_?key)[\w.]*|Security\("


def python_test_plan(fs, runner: str = "pytest") -> TestPlan:
    req = fs.find("requirements.txt")
    pip = "pip install --no-cache-dir --disable-pip-version-check --target /deps"
    if req:
        install = f"{pip} -r {req[0]}"
    elif fs.find("pyproject.toml"):
        install = f"{pip} ."
    else:
        install = "true"
    install += f" && {pip} pytest pytest-cov coverage"
    if runner == "django":
        test = ("python -m coverage run manage.py test --noinput; rc=$?; "
                "python -m coverage xml -o /out/coverage.xml >/dev/null 2>&1; exit $rc")
    else:
        test = ("python -m pytest -q -p no:cacheprovider --junitxml=/out/junit.xml "
                "--cov=. --cov-report=xml:/out/coverage.xml")
    plan = TestPlan(
        image="python:3.12-slim", install_cmd=install, test_cmd=test,
        env={"PYTHONPATH": "/deps:/work", "PYTHONDONTWRITEBYTECODE": "1", "PIP_ROOT_USER_ACTION": "ignore",
             "COVERAGE_FILE": "/tmp/.coverage"},
    )
    if req:
        plan.notes.append(f"Dependencies are installed from {req[0]}.")
    return plan


class FastAPIAdapter(BaseAdapter):
    id = "fastapi"
    name = "FastAPI"
    language = "Python"
    source_exts = (".py",)
    test_path_pattern = r"(^|/)tests?/|(^|/)test_[^/]+\.py$|_test\.py$|(^|/)conftest\.py$"
    auth_marker = _AUTH

    def detect(self, fs):
        if has_dep(python_deps(fs), "fastapi"):
            return 0.92
        if fs.contains(r"\bFastAPI\(", exts=(".py",)):
            return 0.88
        return 0.0

    def dependencies(self, fs):
        return python_deps(fs)

    def discover_endpoints(self, fs):
        files = self.source_files(fs)
        mounted: dict[str, str] = {}  # module or variable name -> prefix given at include_router()
        for rel in files:
            text = fs.text(rel)
            for m in _INCLUDE.finditer(text):
                p = re.search(r"prefix\s*=\s*[\"']([^\"']*)[\"']", m.group(2))
                if p:
                    parts = m.group(1).split(".")
                    mounted[parts[-2] if len(parts) > 1 else parts[0]] = p.group(1)
        endpoints = []
        for rel in files:
            text = fs.text(rel)
            if "@" not in text:
                continue
            stem = rel.rsplit("/", 1)[-1][:-3]
            if stem == "__init__" and "/" in rel:
                stem = rel.split("/")[-2]
            local = {m.group(1): m.group(2) for m in _PREFIX.finditer(text)}
            router_auth = {m.group(1) for m in re.finditer(
                r"(\w+)\s*=\s*APIRouter\((?:[^()]|\([^()]*\))*?dependencies\s*=", text, re.S)}
            for m in _ROUTE.finditer(text):
                var = m.group(1)
                outer = mounted.get(stem, mounted.get(var, ""))
                signature = text[m.start(): m.start() + 700]
                end = re.search(r"\)\s*(->[^:]+)?:\s*\n", signature)
                signature = signature[: end.end()] if end else signature[:400]
                protected = bool(re.search(_AUTH, signature, re.I)) or var in router_auth
                endpoints.append(Endpoint(m.group(2).upper(), join_path(outer, local.get(var, ""), m.group(3)),
                                          rel, line_of(text, m.start()), protected))
        return endpoints

    def test_plan(self, fs):
        return python_test_plan(fs)

    def validate(self, fs):
        out = []
        src = self.source_files(fs)
        for rel in src:
            text = fs.text(rel)
            m = re.search(r"allow_origins\s*=\s*\[\s*[\"']\*[\"']\s*\]", text)
            if m:
                creds = re.search(r"allow_credentials\s*=\s*True", text)
                out.append(finding(
                    "security.cors", Severity.HIGH if creds else Severity.MEDIUM,
                    "CORS allows every origin" + (" with credentials" if creds else ""),
                    "Any website can call this API from a visitor's browser" +
                    (" and send their cookies or auth headers." if creds else "."),
                    "List the exact front-end origins in allow_origins.", rel, line_of(text, m.start()), m.group(0)))
        for rel, line, text in fs.grep(r"uvicorn\.run\([^)]*reload\s*=\s*True|FastAPI\([^)]*debug\s*=\s*True", files=src):
            out.append(finding("config.debug", Severity.MEDIUM, "Debug / auto-reload is enabled in code",
                               "Debug mode returns tracebacks to clients and reload watches the filesystem.",
                               "Drive these flags from environment configuration and keep them off in production.",
                               rel, line, text.strip()))
        if src and not fs.contains(_AUTH, files=src) and not fs.contains(r"HTTPBearer|OAuth2PasswordBearer|APIKeyHeader", files=src):
            out.append(finding("auth.no-framework", Severity.MEDIUM, "No authentication dependency found",
                               "No route uses Depends()/Security() with an authentication callable.",
                               "Protect non-public routes with an auth dependency such as OAuth2PasswordBearer."))
        if src and not fs.contains(r"docs_url\s*=\s*None|openapi_url\s*=\s*None", files=src):
            out.append(finding("security.docs-exposed", Severity.INFO, "Interactive API docs are enabled by default",
                               "/docs and /openapi.json describe every route to anyone who can reach the service.",
                               "Disable or protect docs_url/openapi_url in production if the API is not public."))
        return out
