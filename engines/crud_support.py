"""Shared helpers for the write tests (CRUD lifecycle, business workflows, data consistency).

Safety rules enforced here:
* nothing is written unless the user confirmed the target is a test environment (RunConfig.allow_writes);
* only records created by COOPER QA during this run are updated or deleted, and every one of them is
  deleted again at the end (``Ledger.cleanup``).
"""
from __future__ import annotations

import random
import re
import string
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional

from adapters.base_adapter import normalize_path
from core.models import EngineResult, Endpoint, Status
from engines.base_engine import EngineContext
from engines.common import Target, load_openapi, resolve_ref

PARAM_RX = re.compile(r"(\{[^}]+\}|:[A-Za-z_]\w*|<[^>]+>)$")
MARK = "cooperqa"
SKIP_RESOURCES = re.compile(r"login|logout|register|signup|sign-up|signin|token|auth|password|refresh|health|webhook|"
                            r"upload|import|export|search|callback|verify|reset", re.I)


def run_marker() -> str:
    return f"{MARK}-{uuid.uuid4().hex[:8]}"


def writes_allowed(ctx: EngineContext, result: EngineResult, what: str) -> bool:
    if ctx.config.allow_writes:
        return True
    result.not_tested(f"{what} creates, updates and deletes test records, so it only runs after you confirm in "
                      "Testing Configuration that the target is a test environment (never production).")
    return False


# ---------------------------------------------------------------------- resources
@dataclass
class Resource:
    name: str
    collection: str                      # e.g. /api/items
    item: str = ""                       # e.g. /api/items/{id}
    ops: dict[str, Endpoint] = field(default_factory=dict)   # "create", "list", "read", "update", "patch", "delete"

    @property
    def complete(self) -> bool:
        return "create" in self.ops and "read" in self.ops

    def item_path(self, rid: str) -> str:
        return PARAM_RX.sub(str(rid), self.item) if self.item else f"{self.collection.rstrip('/')}/{rid}"


def find_resources(endpoints: list[Endpoint]) -> list[Resource]:
    """Group endpoints into REST resources: POST /x + GET/PUT/PATCH/DELETE /x/{id}."""
    by_collection: dict[str, Resource] = {}
    for e in endpoints:
        path = e.path.rstrip("/") or "/"
        if SKIP_RESOURCES.search(path):
            continue
        if PARAM_RX.search(path):
            coll = PARAM_RX.sub("", path).rstrip("/")
            if PARAM_RX.search(coll):           # nested /a/{id}/b/{id2}: keep, the parent id stays a sample value
                pass
            res = by_collection.setdefault(normalize_path(coll), Resource(_name(coll), coll))
            res.item = res.item or path
            kind = {"GET": "read", "PUT": "update", "PATCH": "patch", "DELETE": "delete"}.get(e.method)
        else:
            res = by_collection.setdefault(normalize_path(path), Resource(_name(path), path))
            kind = {"POST": "create", "GET": "list"}.get(e.method)
        if kind and kind not in res.ops:
            res.ops[kind] = e
    found = [r for r in by_collection.values() if r.complete and not PARAM_RX.search(r.collection)]
    found.sort(key=lambda r: (-len(r.ops), r.collection))
    return found


def _name(path: str) -> str:
    seg = [s for s in path.split("/") if s and not PARAM_RX.fullmatch(s) and not re.fullmatch(r"v\d+|api", s, re.I)]
    return seg[-1] if seg else "resource"


# ---------------------------------------------------------------------- OpenAPI schemas and payloads
def find_operation(doc: Optional[dict], method: str, path: str) -> Optional[dict]:
    if not doc:
        return None
    want = normalize_path(path)
    for p, item in (doc.get("paths") or {}).items():
        if isinstance(item, dict) and (normalize_path(p) == want or want.endswith(normalize_path(p))):
            op = item.get(method.lower())
            if isinstance(op, dict):
                return op
    return None


def body_schema(doc: Optional[dict], op: Optional[dict]) -> Optional[dict]:
    if not doc or not op:
        return None
    if "requestBody" in op:
        content = (resolve_ref(doc, op["requestBody"]) or {}).get("content") or {}
        media = content.get("application/json") or next(iter(content.values()), {})
        schema = resolve_ref(doc, (media or {}).get("schema"))
        return schema if isinstance(schema, dict) else None
    for param in op.get("parameters") or []:            # Swagger 2: in: body
        param = resolve_ref(doc, param)
        if isinstance(param, dict) and param.get("in") == "body":
            schema = resolve_ref(doc, param.get("schema"))
            return schema if isinstance(schema, dict) else None
    return None


def sample_value(doc: dict, schema: Any, key: str, marker: str, depth: int = 0) -> Any:
    schema = resolve_ref(doc, schema) if isinstance(schema, dict) else {}
    if not isinstance(schema, dict) or depth > 4:
        return marker
    for combo in ("allOf", "oneOf", "anyOf"):
        if combo in schema and schema[combo]:
            merged: dict = {}
            for part in schema[combo] if combo == "allOf" else schema[combo][:1]:
                part = resolve_ref(doc, part)
                if isinstance(part, dict):
                    merged.update({k: v for k, v in part.items() if k != "properties"})
                    merged.setdefault("properties", {}).update(part.get("properties") or {})
                    merged.setdefault("required", []).extend(part.get("required") or [])
            schema = merged
    if "example" in schema:
        return schema["example"]
    if "enum" in schema and schema["enum"]:
        return schema["enum"][0]
    if "default" in schema and schema["default"] is not None:
        return schema["default"]
    kind = schema.get("type") or ("object" if "properties" in schema else "string")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), "string")
    fmt = schema.get("format", "")
    lower = key.lower()
    if kind == "object":
        return build_payload(doc, schema, marker, depth + 1)
    if kind == "array":
        return [sample_value(doc, schema.get("items") or {}, key, marker, depth + 1)]
    if kind == "integer":
        low = int(schema.get("minimum", 1) or 1)
        return max(low, 1)
    if kind == "number":
        return float(schema.get("minimum", 1) or 1) + 0.5
    if kind == "boolean":
        return True
    if fmt == "email" or "email" in lower:
        return f"{marker}@example.test"
    if fmt in ("date-time",) or lower.endswith(("_at", "at")) and "date" in lower:
        return "2030-01-01T12:00:00Z"
    if fmt == "date":
        return "2030-01-01"
    if fmt == "uuid":
        return str(uuid.uuid4())
    if fmt in ("uri", "url") or "url" in lower:
        return "https://example.test/" + marker
    if "password" in lower:
        return "Cq!" + "".join(random.choices(string.ascii_letters + string.digits, k=12)) + "9a"
    if "phone" in lower:
        return "+15555550100"
    text = f"{marker}-{key}"
    max_len = schema.get("maxLength")
    if isinstance(max_len, int) and max_len > 0:
        text = text[:max_len]
    min_len = schema.get("minLength")
    if isinstance(min_len, int) and len(text) < min_len:
        text = text.ljust(min_len, "x")
    return text


READ_ONLY = re.compile(r"^(id|_id|uuid|created_?at|updated_?at|createdAt|updatedAt|deleted_?at|version)$", re.I)


def build_payload(doc: dict, schema: dict, marker: str, depth: int = 0) -> dict:
    schema = resolve_ref(doc, schema) or {}
    out = {}
    for key, prop in (schema.get("properties") or {}).items():
        prop = resolve_ref(doc, prop)
        if READ_ONLY.match(key) or (isinstance(prop, dict) and prop.get("readOnly")):
            continue
        out[key] = sample_value(doc, prop, key, marker, depth)
    return out


def fallback_payload(name: str, marker: str) -> dict:
    """Used when no schema is published: common field names, clearly marked as test data."""
    return {"name": f"{marker}-{name}", "title": f"{marker}-{name}", "description": f"Created by COOPER QA test {marker}"}


def invalid_payloads(doc: Optional[dict], schema: Optional[dict], valid: dict) -> list[tuple[str, Any]]:
    """Bodies the API should reject with 4xx."""
    cases: list[tuple[str, Any]] = [("empty body", {}), ("JSON array instead of an object", [valid]),
                                    ("malformed JSON", "<<raw:{\"cooperqa\": [unterminated>>")]
    if schema and doc:
        props = schema.get("properties") or {}
        for key in (schema.get("required") or [])[:3]:
            if key in valid:
                cases.append((f"missing required field '{key}'", {k: v for k, v in valid.items() if k != key}))
        for key, prop in list(props.items())[:6]:
            prop = resolve_ref(doc, prop) or {}
            if key not in valid:
                continue
            kind = prop.get("type")
            if kind in ("integer", "number"):
                cases.append((f"text in numeric field '{key}'", {**valid, key: "not-a-number"}))
            elif kind == "string":
                cases.append((f"number in text field '{key}'", {**valid, key: {"nested": 123}}))
                if isinstance(prop.get("maxLength"), int):
                    cases.append((f"'{key}' longer than maxLength", {**valid, key: "x" * (prop["maxLength"] + 10)}))
                if prop.get("format") == "email":
                    cases.append((f"invalid e-mail in '{key}'", {**valid, key: "not-an-email"}))
            elif kind == "boolean":
                cases.append((f"text in boolean field '{key}'", {**valid, key: "maybe"}))
    return cases[:9]


def update_payload(valid: dict, marker: str) -> tuple[dict, Optional[str]]:
    """A copy of the payload with one text field changed; returns (payload, changed key)."""
    for key, value in valid.items():
        if isinstance(value, str) and "@" not in value and not READ_ONLY.match(key) and "password" not in key.lower():
            return {**valid, key: f"{marker}-updated"}, key
    return dict(valid), None


# ---------------------------------------------------------------------- responses
ID_KEYS = ("id", "_id", "uuid", "ID", "Id", "key", "pk")


def extract_id(resp, name: str = "") -> Optional[str]:
    if resp is None:
        return None
    try:
        data = resp.json()
    except ValueError:
        data = None
    candidates = [data]
    if isinstance(data, dict):
        for wrap in ("data", "result", "item", "record", name, name.rstrip("s")):
            if isinstance(data.get(wrap), dict):
                candidates.append(data[wrap])
    for c in candidates:
        if isinstance(c, dict):
            for key in ID_KEYS + (f"{name.rstrip('s')}Id", f"{name.rstrip('s')}_id"):
                if key in c and isinstance(c[key], (str, int)) and str(c[key]):
                    return str(c[key])
    loc = resp.headers.get("location", "")
    if loc:
        tail = loc.rstrip("/").rsplit("/", 1)[-1]
        if tail:
            return tail
    return None


def unwrap(data: Any, name: str = "") -> Any:
    if isinstance(data, dict):
        for wrap in ("data", "result", "item", "record", name, name.rstrip("s")):
            if isinstance(data.get(wrap), dict):
                return data[wrap]
    return data


def norm_key(key: str) -> str:
    return re.sub(r"[_\-]", "", key).lower()


def mismatches(sent: dict, got: Any) -> list[str]:
    """Fields we sent whose value comes back different (ignores fields the API does not echo)."""
    if not isinstance(got, dict):
        return []
    index = {norm_key(k): v for k, v in got.items()}
    out = []
    for key, value in sent.items():
        if isinstance(value, (dict, list)) or "password" in key.lower():
            continue
        other = index.get(norm_key(key))
        if other is None:
            continue
        if str(other).strip().lower() != str(value).strip().lower() and not (
                isinstance(value, (int, float)) and isinstance(other, (int, float)) and float(value) == float(other)):
            out.append(f"{key}: sent {value!r}, got {other!r}")
    return out


def send_json(target: Target, method: str, path: str, body: Any, headers: dict, cookies=None):
    if isinstance(body, str) and body.startswith("<<raw:"):
        return target.request(method, path, content=body[6:-2].encode(), cookies=cookies,
                              headers={**headers, "Content-Type": "application/json"})
    return target.request(method, path, json=body, headers=headers, cookies=cookies)


def show(resp) -> str:
    return "no response" if resp is None else f"HTTP {resp.status_code}"


def ctx_of(method: str, path: str, resp, assertion: str = "", expected: str = "") -> dict:
    """Structured context for the diagnosis panel."""
    return {"endpoint": f"{method} {path}", "assertion": assertion, "expected": expected,
            "actual": show(resp), "status_code": None if resp is None else resp.status_code,
            "body": "" if resp is None else resp.text[:1500]}


# ---------------------------------------------------------------------- cleanup ledger
@dataclass
class Created:
    resource: Resource
    rid: str
    payload: dict
    deleted: bool = False


class Ledger:
    """Every record COOPER QA creates is listed here and deleted again at the end of the module."""

    def __init__(self, target: Target, headers: dict, cookies=None) -> None:
        self.target, self.headers, self.cookies = target, headers, cookies
        self.items: list[Created] = []

    def add(self, resource: Resource, rid: Optional[str], payload: dict) -> Optional[Created]:
        if not rid:
            return None
        item = Created(resource, rid, payload)
        self.items.append(item)
        return item

    def cleanup(self, result: EngineResult) -> None:
        left = [c for c in self.items if not c.deleted]
        failed = []
        for c in left:
            if "delete" not in c.resource.ops:
                failed.append(f"{c.resource.name} {c.rid} (no DELETE endpoint)")
                continue
            resp = self.target.request("DELETE", c.resource.item_path(c.rid), headers=self.headers, cookies=self.cookies)
            if resp is not None and (resp.status_code < 300 or resp.status_code in (404, 410)):
                c.deleted = True
            else:
                failed.append(f"{c.resource.name} {c.rid}")
        if self.items:
            result.test("Clean-up of test records", Status.PASSED if not failed else Status.WARNING,
                        f"{len(self.items)} test record(s) created, {len(self.items) - len(failed)} removed"
                        + (f"; could not remove: {', '.join(failed[:6])}" if failed else ""))
            if failed:
                result.limit("Some records created by COOPER QA could not be deleted automatically (marked with "
                             f"'{MARK}' in their text fields): " + ", ".join(failed[:10]))


def schema_for(ctx: EngineContext, method: str, path: str) -> tuple[Optional[dict], Optional[dict]]:
    doc, _ = load_openapi(ctx)
    op = find_operation(doc, method, path)
    return doc, body_schema(doc, op)

