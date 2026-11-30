"""Request model and runner behind the API Client (a Postman-style tool) and the custom API checks.

Everything stays in memory. Collections are written to disk only when the user exports one to a file they
pick, and read only from a file they choose to import (Postman v2.1 collections are supported).
"""
from __future__ import annotations

import base64
import json
import re
import shlex
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Optional
from urllib.parse import urlencode, urlsplit, urlunsplit, parse_qsl

import httpx

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")
BODY_MODES = ("none", "json", "text", "form", "urlencoded")
AUTH_MODES = ("none", "bearer", "basic", "apikey")
ASSERTIONS = {
    "status_equals": "Status code equals",
    "status_in": "Status code is one of (comma list)",
    "status_lt": "Status code is below",
    "time_below": "Response time below (ms)",
    "body_contains": "Body contains text",
    "body_not_contains": "Body does not contain text",
    "json_equals": "JSON path equals",
    "json_exists": "JSON path exists",
    "header_exists": "Header exists",
    "header_equals": "Header equals",
    "content_type": "Content type contains",
    "is_json": "Body is valid JSON",
}
VAR_RX = re.compile(r"\{\{\s*([\w.\-]+)\s*\}\}")
USER_AGENT = "COOPER-QA/1.0 (API client)"


@dataclass
class KeyValue:
    key: str = ""
    value: str = ""
    enabled: bool = True


@dataclass
class Assertion:
    kind: str = "status_equals"
    target: str = ""        # JSON path or header name
    expected: str = "200"
    enabled: bool = True


@dataclass
class Extraction:
    variable: str = ""
    source: str = "json"    # json | header | status
    path: str = "$.id"


@dataclass
class ApiRequest:
    name: str = "New request"
    method: str = "GET"
    url: str = "{{base_url}}/"
    params: list[KeyValue] = field(default_factory=list)
    headers: list[KeyValue] = field(default_factory=list)
    body_mode: str = "none"
    body: str = ""
    form: list[KeyValue] = field(default_factory=list)
    auth_mode: str = "none"
    auth_value: str = ""     # token, "user:password" or the API key value
    auth_key: str = "X-API-Key"
    assertions: list[Assertion] = field(default_factory=list)
    extract: list[Extraction] = field(default_factory=list)
    include_in_assessment: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])

    def copy(self) -> "ApiRequest":
        return request_from_dict({**asdict(self), "id": uuid.uuid4().hex[:10], "name": self.name + " (copy)"})


@dataclass
class ApiResponse:
    status: int = 0
    reason: str = ""
    headers: list[tuple[str, str]] = field(default_factory=list)
    body: bytes = b""
    elapsed_ms: float = 0.0
    error: str = ""
    url: str = ""
    method: str = ""

    @property
    def size(self) -> int:
        return len(self.body)

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def header(self, name: str) -> str:
        for k, v in self.headers:
            if k.lower() == name.lower():
                return v
        return ""

    def json(self) -> Any:
        return json.loads(self.text)


@dataclass
class AssertionResult:
    assertion: Assertion
    passed: bool
    actual: str
    message: str


# ---------------------------------------------------------------------- variables
def substitute(text: str, env: dict[str, str]) -> str:
    return VAR_RX.sub(lambda m: str(env.get(m.group(1), m.group(0))), text or "")


def unresolved(req: ApiRequest, env: dict[str, str]) -> list[str]:
    parts = [req.url, req.body, req.auth_value] + [kv.key + kv.value for kv in req.params + req.headers + req.form]
    return sorted({m for part in parts for m in VAR_RX.findall(part or "") if m not in env})


def build(req: ApiRequest, env: dict[str, str]) -> tuple[str, str, dict[str, str], Optional[bytes]]:
    """Resolve variables and return (method, url, headers, body)."""
    url = substitute(req.url.strip(), env)
    if url and not re.match(r"^https?://", url, re.I):
        url = "http://" + url
    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    query += [(substitute(p.key, env), substitute(p.value, env)) for p in req.params if p.enabled and p.key]
    url = urlunsplit((parts.scheme, parts.netloc, parts.path or "/", urlencode(query), parts.fragment))
    headers = {"User-Agent": USER_AGENT}
    body: Optional[bytes] = None
    if req.body_mode == "json":
        headers["Content-Type"] = "application/json"
        body = substitute(req.body, env).encode("utf-8")
    elif req.body_mode == "text":
        headers["Content-Type"] = "text/plain"
        body = substitute(req.body, env).encode("utf-8")
    elif req.body_mode == "urlencoded":
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        body = urlencode([(substitute(f.key, env), substitute(f.value, env)) for f in req.form if f.enabled and f.key]).encode()
    elif req.body_mode == "form":
        boundary = "----cooperqa" + uuid.uuid4().hex[:16]
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        chunks = []
        for f in req.form:
            if f.enabled and f.key:
                chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{substitute(f.key, env)}"\r\n\r\n'
                              f'{substitute(f.value, env)}\r\n')
        body = ("".join(chunks) + f"--{boundary}--\r\n").encode("utf-8")
    value = substitute(req.auth_value, env)
    if req.auth_mode == "bearer" and value:
        headers["Authorization"] = "Bearer " + value.removeprefix("Bearer ").strip()
    elif req.auth_mode == "basic" and value:
        headers["Authorization"] = "Basic " + base64.b64encode(value.encode()).decode()
    elif req.auth_mode == "apikey" and value:
        headers[substitute(req.auth_key, env) or "X-API-Key"] = value
    for h in req.headers:
        if h.enabled and h.key:
            headers[substitute(h.key, env)] = substitute(h.value, env)
    return req.method.upper(), url, headers, body


def send(req: ApiRequest, env: dict[str, str], timeout: float = 30.0, verify: bool = True,
         client: Optional[httpx.Client] = None) -> ApiResponse:
    method, url, headers, body = build(req, env)
    out = ApiResponse(url=url, method=method)
    missing = unresolved(req, env)
    if missing:
        out.error = "Unknown variable(s): " + ", ".join("{{" + m + "}}" for m in missing)
        return out
    own = client is None
    client = client or httpx.Client(timeout=timeout, verify=verify, follow_redirects=False)
    started = time.perf_counter()
    try:
        resp = client.request(method, url, headers=headers, content=body)
        out.status, out.reason = resp.status_code, resp.reason_phrase
        out.headers = list(resp.headers.items())
        out.body = resp.content[:20_000_000]
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, UnicodeError) as exc:
        out.error = f"{type(exc).__name__}: {exc}"
    finally:
        out.elapsed_ms = (time.perf_counter() - started) * 1000
        if own:
            client.close()
    return out


# ---------------------------------------------------------------------- JSON path, assertions, extraction
_TOKEN = re.compile(r"\.([\w\-$]+)|\[(\d+)\]|\[['\"]([^'\"]+)['\"]\]")


def json_path(data: Any, path: str) -> tuple[bool, Any]:
    """Minimal JSONPath: $.a.b[0].c or a.b.0.c. Returns (found, value)."""
    path = (path or "$").strip()
    if path in ("$", ""):
        return True, data
    if not path.startswith("$"):
        path = "$." + path
    cur = data
    rest = path[1:]
    for m in _TOKEN.finditer(rest):
        key, idx, quoted = m.group(1), m.group(2), m.group(3)
        if idx is not None or (key is not None and key.isdigit() and isinstance(cur, list)):
            i = int(idx if idx is not None else key)
            if not isinstance(cur, list) or i >= len(cur):
                return False, None
            cur = cur[i]
        else:
            k = quoted if quoted is not None else key
            if not isinstance(cur, dict) or k not in cur:
                return False, None
            cur = cur[k]
    return True, cur


def _text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def evaluate(assertions: list[Assertion], resp: ApiResponse) -> list[AssertionResult]:
    out = []
    parsed, parsed_ok = None, False
    try:
        parsed, parsed_ok = resp.json(), True
    except ValueError:
        pass
    for a in assertions:
        if not a.enabled:
            continue
        exp = a.expected.strip()
        passed, actual = False, ""
        if resp.error:
            out.append(AssertionResult(a, False, "no response", resp.error))
            continue
        k = a.kind
        try:
            if k == "status_equals":
                actual, passed = str(resp.status), str(resp.status) == exp
            elif k == "status_in":
                actual, passed = str(resp.status), str(resp.status) in [x.strip() for x in exp.split(",")]
            elif k == "status_lt":
                actual, passed = str(resp.status), resp.status < int(exp or "400")
            elif k == "time_below":
                actual, passed = f"{resp.elapsed_ms:.0f}", resp.elapsed_ms < float(exp or "1000")
            elif k == "body_contains":
                actual, passed = f"{resp.size} bytes", exp in resp.text
            elif k == "body_not_contains":
                actual, passed = f"{resp.size} bytes", exp not in resp.text
            elif k == "is_json":
                actual, passed = ("valid JSON" if parsed_ok else "not JSON"), parsed_ok
            elif k == "content_type":
                actual = resp.header("content-type")
                passed = exp.lower() in actual.lower()
            elif k == "header_exists":
                actual = resp.header(a.target)
                passed = bool(actual)
            elif k == "header_equals":
                actual = resp.header(a.target)
                passed = actual == exp
            elif k in ("json_equals", "json_exists"):
                if not parsed_ok:
                    actual = "body is not JSON"
                else:
                    found, value = json_path(parsed, a.target)
                    actual = _text(value) if found else "(missing)"
                    passed = found if k == "json_exists" else found and (actual == exp or _text(value).strip('"') == exp)
        except (TypeError, ValueError) as exc:
            actual, passed = f"invalid assertion: {exc}", False
        label = ASSERTIONS.get(k, k) + (f" [{a.target}]" if a.target else "") + (f" {exp}" if exp and k not in ("is_json", "json_exists", "header_exists") else "")
        out.append(AssertionResult(a, passed, actual, label))
    return out


def extract(rules: list[Extraction], resp: ApiResponse, env: dict[str, str]) -> dict[str, str]:
    """Copy values from a response into variables for the next requests (chaining)."""
    got = {}
    for r in rules:
        if not r.variable:
            continue
        value = None
        if r.source == "status":
            value = str(resp.status)
        elif r.source == "header":
            value = resp.header(r.path) or None
        else:
            try:
                found, v = json_path(resp.json(), r.path)
                value = (v if isinstance(v, str) else json.dumps(v)) if found else None
            except ValueError:
                value = None
        if value is not None:
            got[r.variable] = value
            env[r.variable] = value
    return got


# ---------------------------------------------------------------------- export formats
def to_curl(req: ApiRequest, env: dict[str, str], hide_secrets: bool = True) -> str:
    method, url, headers, body = build(req, env)
    parts = ["curl", "-X", method, shlex.quote(url)]
    for k, v in headers.items():
        if k == "User-Agent":
            continue
        if hide_secrets and k.lower() in ("authorization", "x-api-key", "cookie") or k == req.auth_key and req.auth_mode == "apikey":
            v = "<hidden>"
        parts += ["-H", shlex.quote(f"{k}: {v}")]
    if body:
        parts += ["--data-raw", shlex.quote(body.decode("utf-8", errors="replace"))]
    return " ".join(parts)


def request_from_dict(d: dict) -> ApiRequest:
    def kvs(items):
        return [KeyValue(**{k: v for k, v in i.items() if k in ("key", "value", "enabled")}) for i in items or []]
    return ApiRequest(
        name=d.get("name", "Request"), method=d.get("method", "GET"), url=d.get("url", ""), params=kvs(d.get("params")),
        headers=kvs(d.get("headers")), body_mode=d.get("body_mode", "none"), body=d.get("body", ""), form=kvs(d.get("form")),
        auth_mode=d.get("auth_mode", "none"), auth_value="", auth_key=d.get("auth_key", "X-API-Key"),
        assertions=[Assertion(**a) for a in d.get("assertions") or []],
        extract=[Extraction(**e) for e in d.get("extract") or []],
        include_in_assessment=bool(d.get("include_in_assessment")), id=d.get("id") or uuid.uuid4().hex[:10])


def export_collection(requests: list[ApiRequest], variables: dict[str, str], name: str = "COOPER QA collection") -> str:
    """Postman v2.1 collection. Secrets (auth values) are never exported."""
    items = []
    for r in requests:
        body: dict[str, Any] = {}
        if r.body_mode in ("json", "text"):
            body = {"mode": "raw", "raw": r.body, "options": {"raw": {"language": "json" if r.body_mode == "json" else "text"}}}
        elif r.body_mode in ("form", "urlencoded"):
            body = {"mode": "formdata" if r.body_mode == "form" else "urlencoded",
                    ("formdata" if r.body_mode == "form" else "urlencoded"):
                        [{"key": f.key, "value": f.value, "disabled": not f.enabled} for f in r.form]}
        auth = {"type": "noauth"}
        if r.auth_mode == "bearer":
            auth = {"type": "bearer", "bearer": [{"key": "token", "value": "{{token}}"}]}
        elif r.auth_mode == "basic":
            auth = {"type": "basic", "basic": []}
        elif r.auth_mode == "apikey":
            auth = {"type": "apikey", "apikey": [{"key": "key", "value": r.auth_key}, {"key": "in", "value": "header"}]}
        items.append({
            "name": r.name,
            "request": {"method": r.method, "url": {"raw": r.url,
                                                     "query": [{"key": p.key, "value": p.value, "disabled": not p.enabled} for p in r.params]},
                        "header": [{"key": h.key, "value": h.value, "disabled": not h.enabled} for h in r.headers
                                   if h.key.lower() not in ("authorization", "cookie")],
                        "body": body, "auth": auth},
            "cooperqa": {"assertions": [asdict(a) for a in r.assertions], "extract": [asdict(e) for e in r.extract],
                         "include_in_assessment": r.include_in_assessment},
        })
    doc = {"info": {"name": name, "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
           "item": items,
           "variable": [{"key": k, "value": v} for k, v in variables.items() if not _secret_name(k)]}
    return json.dumps(doc, indent=2)


def _secret_name(name: str) -> bool:
    return bool(re.search(r"token|secret|password|pass|key|auth|cookie", name, re.I))


def import_collection(text: str) -> tuple[list[ApiRequest], dict[str, str]]:
    """Read a Postman v2.0/2.1 collection (folders are flattened)."""
    doc = json.loads(text)
    if not isinstance(doc, dict) or "item" not in doc:
        raise ValueError("This file is not a Postman collection (no 'item' list).")
    out: list[ApiRequest] = []

    def walk(items, prefix=""):
        for it in items or []:
            if not isinstance(it, dict):
                continue
            if "item" in it:
                walk(it["item"], prefix + it.get("name", "") + " / ")
                continue
            r = it.get("request")
            if not isinstance(r, dict):
                continue
            url = r.get("url", "")
            params = []
            if isinstance(url, dict):
                params = [KeyValue(q.get("key", ""), str(q.get("value", "")), not q.get("disabled", False))
                          for q in url.get("query") or [] if isinstance(q, dict)]
                url = (url.get("raw") or "").split("?", 1)[0]
            req = ApiRequest(name=prefix + it.get("name", "Request"), method=str(r.get("method", "GET")).upper(), url=url,
                             params=params,
                             headers=[KeyValue(h.get("key", ""), str(h.get("value", "")), not h.get("disabled", False))
                                      for h in r.get("header") or [] if isinstance(h, dict)])
            body = r.get("body") or {}
            mode = body.get("mode")
            if mode == "raw":
                lang = ((body.get("options") or {}).get("raw") or {}).get("language", "")
                req.body_mode = "json" if lang == "json" or str(body.get("raw", "")).lstrip().startswith(("{", "[")) else "text"
                req.body = body.get("raw", "")
            elif mode in ("formdata", "urlencoded"):
                req.body_mode = "form" if mode == "formdata" else "urlencoded"
                req.form = [KeyValue(f.get("key", ""), str(f.get("value", "")), not f.get("disabled", False))
                            for f in body.get(mode) or [] if isinstance(f, dict)]
            auth = (r.get("auth") or {}).get("type", "noauth")
            req.auth_mode = {"bearer": "bearer", "basic": "basic", "apikey": "apikey"}.get(auth, "none")
            if req.auth_mode == "bearer":
                req.auth_value = "{{token}}"
            extra = it.get("cooperqa") or {}
            req.assertions = [Assertion(**a) for a in extra.get("assertions") or []]
            req.extract = [Extraction(**e) for e in extra.get("extract") or []]
            req.include_in_assessment = bool(extra.get("include_in_assessment"))
            out.append(req)

    walk(doc.get("item"))
    variables = {v.get("key", ""): str(v.get("value", "")) for v in doc.get("variable") or [] if isinstance(v, dict) and v.get("key")}
    return out, variables


def pretty(resp: ApiResponse) -> str:
    try:
        return json.dumps(resp.json(), indent=2, ensure_ascii=False)
    except ValueError:
        return resp.text
