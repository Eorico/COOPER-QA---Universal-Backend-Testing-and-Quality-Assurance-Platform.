"""Helpers shared by the engines: static rule matching, HTTP access to the target, OpenAPI."""
from __future__ import annotations

import json
import re
import time
from collections import Counter
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlsplit

import httpx

from adapters.base_adapter import join_path, normalize_path
from core.models import Endpoint, EngineResult, Severity
from core.project_scanner import file_ext
from engines.base_engine import EngineContext
from utils.security import redact
from utils.validators import is_local_host, validate_url

PY = (".py",)
JS = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx")
JAVA = (".java", ".kt")
CS = (".cs",)
PHP = (".php",)
CODE = PY + JS + JAVA + CS + PHP + (".go", ".rb")
CFG = (".env", ".properties", ".yml", ".yaml", ".json", ".xml", ".ini", ".toml", ".config", ".conf", ".cfg")
_COMMENT = re.compile(r"^\s*(#|//|\*|/\*|<!--|--\s)")
_SKIP_FILES = re.compile(r"(package-lock\.json|composer\.lock|yarn\.lock|pnpm-lock\.yaml|\.min\.(js|css)|\.map)$")

USER_AGENT = "COOPER-QA/1.0 (authorized quality assessment)"

LEAK_RX = re.compile(
    r"Traceback \(most recent call last\)|\bat [\w.$]+\([\w$]+\.(java|kt):\d+\)|"
    r"at [\w.<>$ ]+ in [^\n]+\.cs:line \d+|\bat .+ \((?:/|[A-Z]:\\)[^)]*\.(?:js|ts):\d+:\d+\)|"
    r"Whitelabel Error Page|SQLSTATE\[|<b>(?:Fatal error|Warning|Notice)</b>:|"
    r"DJANGO_SETTINGS_MODULE|Werkzeug Debugger|System\.\w+Exception:|org\.springframework\.\w+", re.I)

SQL_ERROR_RX = re.compile(
    r"SQL syntax.*MySQL|Warning.*\bmysqli?_|valid MySQL result|PostgreSQL.*ERROR|unterminated quoted string|"
    r"pg_query\(\)|syntax error at or near|SQLite3?::|sqlite3\.OperationalError|ORA-\d{5}|"
    r"Microsoft OLE DB|Unclosed quotation mark|SqlException|SQLSTATE\[\w+\]|psycopg2\.errors|"
    r"com\.mysql\.jdbc|org\.hibernate\.exception|You have an error in your SQL", re.I)


# ---------------------------------------------------------------------------
# Static rules
# ---------------------------------------------------------------------------
@dataclass
class Rule:
    id: str
    pattern: str
    severity: Severity
    title: str
    description: str
    fix: str
    exts: Optional[tuple[str, ...]] = None
    flags: int = re.I
    in_comments: bool = False

    def __post_init__(self) -> None:
        self.rx = re.compile(self.pattern, self.flags)


def run_rules(ctx: EngineContext, result: EngineResult, rules: list[Rule], per_rule: int = 6,
              per_file: int = 2, include_tests: bool = False, files: Optional[list[str]] = None) -> Counter:
    """Apply regex rules to project files. Evidence is redacted; floods are capped and counted."""
    totals: Counter = Counter()
    pool = files if files is not None else ctx.fs.files
    for i, rel in enumerate(pool):
        if i % 50 == 0:
            ctx.check()
        if _SKIP_FILES.search(rel):
            continue
        ext = file_ext(rel)
        applicable = [r for r in rules if r.exts is None or ext in r.exts]
        if not applicable or (not include_tests and ctx.adapter.is_test_file(rel)):
            continue
        text = ctx.fs.text(rel)
        if not text:
            continue
        for rule in applicable:
            in_file = 0
            for m in rule.rx.finditer(text):
                start = text.rfind("\n", 0, m.start()) + 1
                end = text.find("\n", m.start())
                line = text[start: end if end != -1 else len(text)]
                if len(line) > 1000 or (not rule.in_comments and _COMMENT.match(line)):
                    continue
                totals[rule.id] += 1
                in_file += 1
                if totals[rule.id] <= per_rule and in_file <= per_file:
                    result.add(rule.severity, rule.title, rule.description, rule.fix, rel,
                               text.count("\n", 0, m.start()) + 1, redact(line.strip())[:240], rule.id)
    for rule in rules:
        shown = sum(1 for f in result.findings if f.rule == rule.id)
        if totals[rule.id] > shown:
            for f in result.findings:
                if f.rule == rule.id:
                    f.description += f" ({totals[rule.id]} occurrences in total; the first {shown} are listed.)"
                    break
    return totals


# ---------------------------------------------------------------------------
# Live target access
# ---------------------------------------------------------------------------
class Target:
    """Thin wrapper around an HTTP client bound to the user-supplied base URL."""

    def __init__(self, ctx: EngineContext) -> None:
        cfg = ctx.config
        self.base = cfg.target_url.strip().rstrip("/")
        parts = urlsplit(self.base)
        self.host = parts.hostname or ""
        self.port = parts.port or (443 if parts.scheme == "https" else 80)
        self.scheme = parts.scheme
        self.is_local = is_local_host(self.host)
        self.requests = 0
        self.client = httpx.Client(timeout=cfg.request_timeout, verify=cfg.verify_tls, follow_redirects=False,
                                   headers={"User-Agent": USER_AGENT, "Accept": "application/json, */*;q=0.5"})
        self.reachable: Optional[bool] = None
        self.message = ""

    def url(self, path: str) -> str:
        if path.startswith(("http://", "https://")):
            return path
        return self.base + (path if path.startswith("/") else "/" + path)

    def request(self, method: str, path: str, **kwargs: Any) -> Optional[httpx.Response]:
        self.requests += 1
        try:
            return self.client.request(method, self.url(path), **kwargs)
        except (httpx.HTTPError, httpx.InvalidURL, ValueError, UnicodeError) as exc:
            self.message = f"{type(exc).__name__}: {exc}"
            return None

    def timed(self, method: str, path: str, **kwargs: Any) -> tuple[Optional[httpx.Response], float]:
        started = time.perf_counter()
        resp = self.request(method, path, **kwargs)
        return resp, (time.perf_counter() - started) * 1000

    def close(self) -> None:
        self.client.close()


def get_target(ctx: EngineContext) -> tuple[str, Optional[Target]]:
    """Returns ('none' | 'invalid' | 'unreachable' | 'ok', target)."""
    if not ctx.config.target_url.strip():
        return "none", None
    if not validate_url(ctx.config.target_url)[0]:
        return "invalid", None
    target: Optional[Target] = ctx.shared.get("target")
    if target is None:
        target = Target(ctx)
        ctx.shared["target"] = target
        resp = target.request("GET", "/")
        target.reachable = resp is not None
        if resp is None:
            ctx.log(f"Target {target.base} is not reachable: {target.message}")
    return ("ok" if target.reachable else "unreachable"), target


def require_target(ctx: EngineContext, result: EngineResult, what: str) -> Optional[Target]:
    """Common preamble for engines that only work against a running instance."""
    state, target = get_target(ctx)
    if state == "none":
        result.not_tested(f"No target URL was provided, so {what} could not run. "
                          "Start the application and enter its base URL in Testing Configuration.")
    elif state == "invalid":
        result.not_tested("The target URL is not a valid http(s) URL.")
    elif state == "unreachable":
        result.inconclusive(f"The target {ctx.config.target_url} did not respond ({target.message[:160]}).")
    return target if state == "ok" else None


@dataclass
class AuthSession:
    token: str = ""
    cookies: Optional[httpx.Cookies] = None
    response: Optional[httpx.Response] = None
    mode: str = ""

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}


_TOKEN_KEYS = ("access_token", "accessToken", "token", "jwt", "id_token", "idToken", "authToken", "auth_token")


def extract_token(payload: Any, depth: int = 0) -> str:
    if isinstance(payload, dict) and depth < 3:
        for key in _TOKEN_KEYS:
            if isinstance(payload.get(key), str) and payload[key]:
                return payload[key]
        for value in payload.values():
            found = extract_token(value, depth + 1)
            if found:
                return found
    return ""


def try_login(target: Target, path: str, username: str, password: str) -> tuple[Optional[httpx.Response], str]:
    """Attempt a login with JSON, then form encoding. Returns the last response and the mode that worked."""
    resp = target.request("POST", path, json={"username": username, "email": username, "password": password})
    if resp is not None and resp.status_code < 400:
        return resp, "json"
    form = target.request("POST", path, data={"username": username, "email": username, "password": password,
                                              "grant_type": "password"})
    if form is not None and form.status_code < 400:
        return form, "form"
    return (form if form is not None else resp), ""


def get_auth(ctx: EngineContext) -> AuthSession:
    """Session built from the credentials the user typed in for this run (memory only)."""
    if "auth" in ctx.shared:
        return ctx.shared["auth"]
    session = AuthSession(token=ctx.config.auth_token.strip().removeprefix("Bearer ").strip())
    cfg = ctx.config
    state, target = get_target(ctx)
    if not session.token and state == "ok" and cfg.auth_login_path and cfg.auth_username and cfg.auth_password:
        resp, mode = try_login(target, cfg.auth_login_path, cfg.auth_username, cfg.auth_password)
        session.response, session.mode = resp, mode
        if resp is not None and mode:
            try:
                session.token = extract_token(resp.json())
            except ValueError:
                session.token = ""
            session.cookies = resp.cookies if len(resp.cookies) else None
            ctx.log("Login succeeded; authenticated checks are enabled.")
        else:
            ctx.log("Login with the supplied credentials did not succeed.")
    ctx.shared["auth"] = session
    return session


# ---------------------------------------------------------------------------
# OpenAPI
# ---------------------------------------------------------------------------
_SPEC_PATHS = ["/openapi.json", "/v3/api-docs", "/swagger/v1/swagger.json", "/swagger.json", "/api-docs",
               "/api/docs-json", "/docs-json", "/api-json", "/api/openapi.json", "/api/schema/?format=json",
               "/swagger/doc.json", "/api/documentation.json"]
_SPEC_FILES = re.compile(r"(^|/)(openapi|swagger|api-docs)[^/]*\.(json|ya?ml)$", re.I)


def _parse_spec(text: str) -> Optional[dict]:
    try:
        doc = json.loads(text)
    except ValueError:
        try:
            import yaml
            doc = yaml.safe_load(text)
        except Exception:  # noqa: BLE001
            return None
    if isinstance(doc, dict) and isinstance(doc.get("paths"), dict) and ("openapi" in doc or "swagger" in doc):
        return doc
    return None


def load_openapi(ctx: EngineContext) -> tuple[Optional[dict], str]:
    if "openapi" in ctx.shared:
        return ctx.shared["openapi"]
    found: tuple[Optional[dict], str] = (None, "")
    state, target = get_target(ctx)
    if state == "ok":
        for path in _SPEC_PATHS:
            resp = target.request("GET", path)
            if resp is not None and resp.status_code == 200 and len(resp.content) < 5_000_000:
                doc = _parse_spec(resp.text)
                if doc:
                    found = (doc, f"{target.base}{path}")
                    break
    if not found[0]:
        for rel in ctx.fs.matching(_SPEC_FILES.pattern):
            doc = _parse_spec(ctx.fs.text(rel))
            if doc:
                found = (doc, rel)
                break
    ctx.shared["openapi"] = found
    return found


def openapi_endpoints(doc: dict) -> list[Endpoint]:
    prefix = doc.get("basePath", "") or ""
    servers = doc.get("servers") or []
    if not prefix and servers and isinstance(servers[0], dict):
        prefix = urlsplit(str(servers[0].get("url", ""))).path
    global_security = bool(doc.get("security"))
    out = []
    for path, item in (doc.get("paths") or {}).items():
        if not isinstance(item, dict):
            continue
        for method, op in item.items():
            if method.lower() in ("get", "post", "put", "delete", "patch") and isinstance(op, dict):
                secured = bool(op["security"]) if "security" in op else global_security
                out.append(Endpoint(method.upper(), join_path(prefix, path), protected=secured or None, source="openapi"))
    return out


def all_endpoints(ctx: EngineContext) -> list[Endpoint]:
    """Endpoints found in code plus any that only appear in the API description."""
    if "endpoints" in ctx.shared:
        return ctx.shared["endpoints"]
    merged = list(ctx.endpoints)
    seen = {(e.method, normalize_path(e.path)) for e in merged}
    doc, _ = load_openapi(ctx)
    if doc:
        for e in openapi_endpoints(doc):
            key = (e.method, normalize_path(e.path))
            if key not in seen:
                seen.add(key)
                merged.append(e)
    ctx.shared["endpoints"] = merged
    return merged


def resolve_ref(doc: dict, schema: Any, depth: int = 0) -> Any:
    while isinstance(schema, dict) and "$ref" in schema and depth < 20:
        node: Any = doc
        for part in str(schema["$ref"]).lstrip("#/").split("/"):
            node = node.get(part.replace("~1", "/").replace("~0", "~")) if isinstance(node, dict) else None
        schema = node
        depth += 1
    return schema


_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


def validate_schema(value: Any, schema: Any, doc: dict, path: str = "$", depth: int = 0) -> list[str]:
    """Small structural validator covering the OpenAPI keywords that matter for response shape."""
    schema = resolve_ref(doc, schema)
    if not isinstance(schema, dict) or depth > 12:
        return []
    errors: list[str] = []
    if value is None:
        types = schema.get("type")
        if schema.get("nullable") or types is None or (isinstance(types, list) and "null" in types):
            return []
        if any(k in schema for k in ("anyOf", "oneOf")):
            return []
        return [f"{path}: null is not allowed"]
    for key in ("allOf",):
        for sub in schema.get(key, []) or []:
            errors += validate_schema(value, sub, doc, path, depth + 1)
    for key in ("anyOf", "oneOf"):
        options = schema.get(key)
        if options:
            if not any(not validate_schema(value, sub, doc, path, depth + 1) for sub in options):
                errors.append(f"{path}: does not match any allowed variant")
            return errors
    expected = schema.get("type")
    if isinstance(expected, list):
        expected = next((t for t in expected if t != "null"), None)
    if expected in _TYPES:
        ok = isinstance(value, _TYPES[expected]) and not (expected in ("integer", "number") and isinstance(value, bool))
        if not ok:
            return errors + [f"{path}: expected {expected}, got {type(value).__name__}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: value is not one of the documented enum values")
    if isinstance(value, dict):
        for name in schema.get("required", []) or []:
            if name not in value:
                errors.append(f"{path}: missing required property '{name}'")
        for name, sub in (schema.get("properties") or {}).items():
            if name in value:
                errors += validate_schema(value[name], sub, doc, f"{path}.{name}", depth + 1)
    elif isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value[:5]):
            errors += validate_schema(item, schema["items"], doc, f"{path}[{i}]", depth + 1)
    return errors[:12]


def response_schema(doc: dict, op: dict, status: int) -> Any:
    responses = op.get("responses") or {}
    spec = responses.get(str(status)) or responses.get(f"{status // 100}XX") or responses.get("default")
    spec = resolve_ref(doc, spec)
    if not isinstance(spec, dict):
        return None
    if "schema" in spec:  # Swagger 2
        return spec["schema"]
    content = spec.get("content") or {}
    for mime, body in content.items():
        if "json" in mime and isinstance(body, dict):
            return body.get("schema")
    return None


def short(text: str, limit: int = 200) -> str:
    text = " ".join((text or "").split())
    return redact(text[:limit] + ("..." if len(text) > limit else ""))
