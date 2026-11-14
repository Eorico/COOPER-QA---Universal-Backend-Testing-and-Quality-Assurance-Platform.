"""Dependency manifest parsers shared by the framework adapters."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET

from core.models import Dependency
from core.project_scanner import ProjectFiles

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
    tomllib = None

_REQ = re.compile(r"^\s*([A-Za-z0-9_.\-]+)\s*(?:\[[^\]]*\])?\s*(?:(==|>=|<=|~=|>|<|!=)\s*([A-Za-z0-9_.\-*+!]+))?")


def _clean(version: str) -> str:
    return re.sub(r"^[\^~>=<v\s]+", "", version or "").split(" ")[0].split(",")[0]


def python_deps(fs: ProjectFiles) -> list[Dependency]:
    deps: dict[str, Dependency] = {}
    for rel in fs.matching(r"(^|/)requirements[^/]*\.txt$") + fs.matching(r"(^|/)requirements/[^/]+\.txt$"):
        for line in fs.text(rel).splitlines():
            line = line.split("#")[0].strip()
            if not line or line.startswith(("-", "git+", "http")):
                continue
            m = _REQ.match(line)
            if m:
                version = m.group(3) if m.group(2) == "==" else ""
                deps.setdefault(m.group(1).lower(), Dependency(m.group(1), version or "", "PyPI", rel))
    for rel in fs.find("pyproject.toml"):
        if not tomllib:
            break
        try:
            data = tomllib.loads(fs.text(rel))
        except Exception:  # noqa: BLE001
            continue
        for spec in data.get("project", {}).get("dependencies", []) or []:
            m = _REQ.match(spec)
            if m:
                deps.setdefault(m.group(1).lower(), Dependency(
                    m.group(1), m.group(3) if m.group(2) == "==" else "", "PyPI", rel))
        poetry = data.get("tool", {}).get("poetry", {}).get("dependencies", {}) or {}
        for name, spec in poetry.items():
            if name.lower() == "python":
                continue
            version = spec if isinstance(spec, str) else (spec.get("version", "") if isinstance(spec, dict) else "")
            pinned = _clean(version) if re.match(r"^=?=?\s*\d[\w.]*$", version or "") else ""
            deps.setdefault(name.lower(), Dependency(name, pinned, "PyPI", rel))
    for rel in fs.find("Pipfile"):
        for m in re.finditer(r'^\s*([A-Za-z0-9_.\-]+)\s*=\s*"(==)?([^"]*)"', fs.text(rel), re.M):
            if m.group(1).lower() not in ("url", "name", "python_version", "verify_ssl"):
                deps.setdefault(m.group(1).lower(), Dependency(
                    m.group(1), m.group(3) if m.group(2) else "", "PyPI", rel))
    return list(deps.values())


def node_deps(fs: ProjectFiles) -> list[Dependency]:
    deps: list[Dependency] = []
    for rel in fs.find("package.json")[:5]:
        try:
            data = json.loads(fs.text(rel) or "{}")
        except ValueError:
            continue
        locked: dict[str, str] = {}
        lock_rel = rel[: -len("package.json")] + "package-lock.json"
        if lock_rel in fs.sizes:
            try:
                lock = json.loads(fs.text(lock_rel) or "{}")
                for key, meta in (lock.get("packages") or {}).items():
                    if key.startswith("node_modules/") and key.count("node_modules/") == 1:
                        locked[key[len("node_modules/"):]] = meta.get("version", "")
                for key, meta in (lock.get("dependencies") or {}).items():
                    locked.setdefault(key, meta.get("version", "") if isinstance(meta, dict) else "")
            except ValueError:
                pass
        for section in ("dependencies", "devDependencies"):
            for name, spec in (data.get(section) or {}).items():
                if not isinstance(spec, str):
                    continue
                version = locked.get(name) or (_clean(spec) if re.match(r"^[\^~]?\d+\.\d+", spec) else "")
                deps.append(Dependency(name, version, "npm", rel))
    return deps


def read_package_json(fs: ProjectFiles) -> dict:
    for rel in fs.find("package.json")[:1]:
        try:
            return json.loads(fs.text(rel) or "{}")
        except ValueError:
            return {}
    return {}


def maven_deps(fs: ProjectFiles) -> list[Dependency]:
    deps: list[Dependency] = []
    for rel in fs.find("pom.xml")[:8]:
        try:
            root = ET.fromstring(re.sub(r'\sxmlns="[^"]+"', "", fs.text(rel), count=1))
        except ET.ParseError:
            continue
        props = {p.tag: (p.text or "").strip() for p in root.findall("./properties/*")}
        parent = root.find("./parent")
        if parent is not None and (parent.findtext("artifactId") or "").startswith("spring-boot"):
            version = parent.findtext("version") or ""
            deps.append(Dependency("org.springframework.boot:spring-boot", version, "Maven", rel))
            props.setdefault("spring-boot.version", version)
        for d in root.iter("dependency"):
            group, artifact = d.findtext("groupId") or "", d.findtext("artifactId") or ""
            version = (d.findtext("version") or "").strip()
            m = re.match(r"^\$\{(.+)\}$", version)
            if m:
                version = props.get(m.group(1), "")
            if not version and group == "org.springframework.boot":
                version = props.get("spring-boot.version", "")
            if group and artifact:
                deps.append(Dependency(f"{group}:{artifact}", version, "Maven", rel))
    for rel in fs.find("build.gradle") + fs.find("build.gradle.kts"):
        text = fs.text(rel)
        boot = re.search(r"org\.springframework\.boot['\"]?\)?\s*version\s*\(?['\"]([\w.\-]+)", text)
        if boot:
            deps.append(Dependency("org.springframework.boot:spring-boot", boot.group(1), "Maven", rel))
        for m in re.finditer(r"['\"]([\w.\-]+):([\w.\-]+)(?::([\w.\-]+))?['\"]", text):
            if "." in m.group(1):
                version = m.group(3) or (boot.group(1) if boot and m.group(1) == "org.springframework.boot" else "")
                deps.append(Dependency(f"{m.group(1)}:{m.group(2)}", version, "Maven", rel))
    return deps


def nuget_deps(fs: ProjectFiles) -> list[Dependency]:
    deps: list[Dependency] = []
    for rel in fs.with_ext(".csproj")[:20]:
        for m in re.finditer(r'<PackageReference\s+Include="([^"]+)"(?:\s+Version="([^"]+)")?', fs.text(rel)):
            deps.append(Dependency(m.group(1), _clean(m.group(2) or ""), "NuGet", rel))
    return deps


def composer_deps(fs: ProjectFiles) -> list[Dependency]:
    deps: list[Dependency] = []
    for rel in fs.find("composer.json")[:3]:
        try:
            data = json.loads(fs.text(rel) or "{}")
        except ValueError:
            continue
        locked: dict[str, str] = {}
        lock_rel = rel[: -len("composer.json")] + "composer.lock"
        if lock_rel in fs.sizes:
            try:
                lock = json.loads(fs.text(lock_rel) or "{}")
                for pkg in (lock.get("packages") or []) + (lock.get("packages-dev") or []):
                    locked[pkg.get("name", "")] = _clean(pkg.get("version", ""))
            except ValueError:
                pass
        for section in ("require", "require-dev"):
            for name, spec in (data.get(section) or {}).items():
                if "/" not in name:
                    continue  # php / ext-* platform requirements
                version = locked.get(name) or (_clean(spec) if re.match(r"^[\^~]?\d+\.\d+\.\d+$", spec) else "")
                deps.append(Dependency(name, version, "Packagist", rel))
    return deps


def has_dep(deps: list[Dependency], *names: str) -> bool:
    wanted = {n.lower() for n in names}
    return any(d.name.lower() in wanted or d.name.lower().split(":")[-1] in wanted for d in deps)
