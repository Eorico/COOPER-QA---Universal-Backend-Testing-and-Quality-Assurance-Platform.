"""Fallback adapter: keeps every engine usable on frameworks without a dedicated adapter."""
from __future__ import annotations

import re

from adapters.base_adapter import BaseAdapter, join_path, line_of
from adapters.manifests import composer_deps, maven_deps, node_deps, nuget_deps, python_deps
from core.models import Endpoint

_LANG = {".py": "Python", ".java": "Java", ".kt": "Kotlin", ".cs": "C#", ".php": "PHP", ".js": "JavaScript",
         ".ts": "TypeScript", ".go": "Go", ".rb": "Ruby", ".rs": "Rust"}
_FLASK = re.compile(r"@\w+\.route\(\s*[\"']([^\"']+)[\"'](?:[^)]*methods\s*=\s*\[([^\]]*)\])?")
_GO = re.compile(r"\.(GET|POST|PUT|DELETE|PATCH|Get|Post|Put|Delete|Patch)\(\s*\"(/[^\"]*)\"")
_GO_STD = re.compile(r"HandleFunc\(\s*\"(?:(GET|POST|PUT|DELETE|PATCH)\s+)?(/[^\"]*)\"")
_RAILS = re.compile(r"^\s*(get|post|put|patch|delete)\s+['\"]([^'\"]+)['\"]", re.M)


class GenericAdapter(BaseAdapter):
    id = "generic"
    name = "Generic backend"
    language = "Unknown"
    source_exts = tuple(_LANG)

    def detect(self, fs):
        return 0.1

    def detect_language(self, fs):
        counts = {lang: fs.by_ext.get(ext, 0) for ext, lang in _LANG.items()}
        best = max(counts, key=counts.get) if counts else "Unknown"
        return best if counts.get(best) else "Unknown"

    def dependencies(self, fs):
        return python_deps(fs) + node_deps(fs) + maven_deps(fs) + nuget_deps(fs) + composer_deps(fs)

    def discover_endpoints(self, fs):
        endpoints = []
        for rel in self.source_files(fs):
            text = fs.text(rel)
            if rel.endswith(".py"):
                for m in _FLASK.finditer(text):
                    methods = re.findall(r"[A-Z]+", m.group(2) or "GET") or ["GET"]
                    for method in methods:
                        endpoints.append(Endpoint(method, join_path(m.group(1)), rel, line_of(text, m.start()),
                                                  bool(re.search(r"login_required|jwt_required|auth", text[max(0, m.start() - 200): m.start() + 200]))))
            elif rel.endswith(".go"):
                for m in _GO.finditer(text):
                    endpoints.append(Endpoint(m.group(1).upper(), m.group(2), rel, line_of(text, m.start())))
                for m in _GO_STD.finditer(text):
                    endpoints.append(Endpoint(m.group(1) or "GET", m.group(2), rel, line_of(text, m.start())))
            elif rel.endswith("routes.rb"):
                for m in _RAILS.finditer(text):
                    endpoints.append(Endpoint(m.group(1).upper(), join_path(m.group(2)), rel, line_of(text, m.start())))
        return endpoints
