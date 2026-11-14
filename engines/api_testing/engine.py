"""J. API Testing - discovery, methods, parameters, response structure, status codes, documentation."""
from __future__ import annotations

from adapters.base_adapter import has_params, normalize_path, sample_path
from core.models import EngineResult, Severity, Status
from engines.base_engine import BaseEngine, EngineContext
from engines.common import (LEAK_RX, all_endpoints, get_auth, get_target, load_openapi, openapi_endpoints,
                            response_schema, short, validate_schema)

MAX_ENDPOINTS = 60


class ApiTestingEngine(BaseEngine):
    id = "api_testing"
    name = "API Testing"
    category = "API Reliability"
    description = "Endpoint discovery, HTTP method and parameter validation, response structure, status codes and documentation."

    def run(self, ctx: EngineContext, result: EngineResult) -> None:
        state, target = get_target(ctx)
        doc, source = load_openapi(ctx)
        endpoints = all_endpoints(ctx)
        code_eps = ctx.endpoints
        result.metrics["Endpoints discovered"] = len(endpoints)
        result.metrics["Endpoints found in code"] = len(code_eps)
        result.metrics["API description"] = source or "not found"
        by_method: dict[str, int] = {}
        for e in endpoints:
            by_method[e.method] = by_method.get(e.method, 0) + 1
        for method, count in sorted(by_method.items()):
            result.metrics[f"{method} endpoints"] = count
        result.test("Endpoint discovery", Status.PASSED if endpoints else Status.WARNING,
                    f"{len(endpoints)} endpoint(s) discovered" if endpoints else "No endpoints could be discovered")
        ctx.log(f"Discovered {len(endpoints)} endpoint(s); API description: {source or 'none'}.")
        self._documentation(ctx, result, doc, source, code_eps)
        ctx.progress(20)

        if state != "ok":
            for label in ("Status code verification", "HTTP method validation", "Request parameter validation",
                          "Response structure validation"):
                result.test(label, Status.NOT_TESTED, "No reachable target URL")
            result.limit("Live API checks (status codes, methods, parameters, response structure) were not run "
                         "because no reachable target URL was provided.")
            if not endpoints:
                result.inconclusive("No endpoints were discovered in the code and no running instance was provided.")
            return

        headers = get_auth(ctx).headers
        gets = [e for e in endpoints if e.method == "GET"][:MAX_ENDPOINTS]
        ops = self._operations(doc) if doc else {}
        ok_status = bad_status = structure_ok = structure_bad = structure_checked = 0
        for i, e in enumerate(gets):
            ctx.check()
            path = sample_path(e.path)
            resp, ms = target.timed("GET", path, headers=headers)
            name = f"GET {e.path}"
            if resp is None:
                bad_status += 1
                result.test(name, False, f"No response: {target.message[:120]}")
                continue
            if resp.status_code >= 500:
                bad_status += 1
                result.test(name, False, f"HTTP {resp.status_code}", ms)
                result.add(Severity.HIGH, f"Server error on {name}",
                           f"The endpoint answered HTTP {resp.status_code} to a plain GET request.",
                           "Reproduce the request, read the server log and handle the failing case.",
                           e.file, e.line, short(resp.text, 200), "api.5xx")
            else:
                ok_status += 1
                note = {401: " (requires authentication)", 403: " (forbidden)", 404: " (not found with sample parameters)"}.get(resp.status_code, "")
                result.test(name, True, f"HTTP {resp.status_code}{note}", ms)
            op = ops.get(("GET", normalize_path(e.path)))
            if op and resp.status_code < 300 and "json" in resp.headers.get("content-type", ""):
                schema = response_schema(doc, op, resp.status_code)
                if schema:
                    structure_checked += 1
                    try:
                        errors = validate_schema(resp.json(), schema, doc)
                    except ValueError:
                        errors = ["Body is not valid JSON"]
                    if errors:
                        structure_bad += 1
                        result.add(Severity.MEDIUM, f"Response of {name} does not match its documented schema",
                                   "Clients generated from the API description will mis-parse this response.",
                                   "Align the implementation and the schema.", e.file, e.line, "; ".join(errors[:5]), "api.schema")
                    else:
                        structure_ok += 1
            ctx.progress(20 + int(40 * (i + 1) / max(1, len(gets))))
        result.test("Status code verification", bad_status == 0, f"{ok_status} endpoint(s) answered without a server error, {bad_status} failed")
        if structure_checked:
            result.test("Response structure validation", structure_bad == 0,
                        f"{structure_ok} of {structure_checked} documented responses match their schema")
        else:
            result.test("Response structure validation", Status.NOT_TESTED,
                        "No JSON response with a documented schema was available to compare")

        self._methods(ctx, result, target, endpoints, headers)
        ctx.progress(80)
        self._parameters(ctx, result, target, gets, headers)
        result.metrics["HTTP requests sent"] = target.requests
        if len([e for e in endpoints if e.method == "GET"]) > MAX_ENDPOINTS:
            result.limit(f"Only the first {MAX_ENDPOINTS} GET endpoints were exercised.")
        result.limit("Only safe requests were sent: GET, OPTIONS and deliberately invalid methods. Write endpoints "
                     "(POST/PUT/PATCH/DELETE) were not called with valid data to avoid changing records.")
        result.limit("Path parameters were filled with the sample value '1', so endpoints that need real IDs may "
                     "answer 404.")

    @staticmethod
    def _operations(doc: dict) -> dict:
        ops = {}
        documented = {(e.method, normalize_path(e.path)) for e in openapi_endpoints(doc)}
        prefix_eps = openapi_endpoints(doc)
        raw = [(m.upper(), p, op) for p, item in (doc.get("paths") or {}).items() if isinstance(item, dict)
               for m, op in item.items() if m.lower() in ("get", "post", "put", "delete", "patch") and isinstance(op, dict)]
        for (method, _path, op), ep in zip(raw, prefix_eps):
            key = (method, normalize_path(ep.path))
            if key in documented:
                ops[key] = op
        return ops

    def _documentation(self, ctx, result, doc, source, code_eps) -> None:
        if not doc:
            result.add(Severity.LOW, "No API documentation found",
                       "No OpenAPI/Swagger description was found in the project or served by the application.",
                       "Publish an OpenAPI description so clients and tests can rely on a contract.", rule="api.docs")
            result.test("API documentation validation", Status.WARNING, "No OpenAPI description found")
            return
        documented = {(e.method, normalize_path(e.path)) for e in openapi_endpoints(doc)}
        in_code = {(e.method, normalize_path(e.path)): e for e in code_eps}
        missing_ops = sum(1 for p, item in (doc.get("paths") or {}).items() if isinstance(item, dict)
                          for m, op in item.items() if isinstance(op, dict) and m.lower() in ("get", "post", "put", "delete", "patch")
                          and not op.get("responses"))
        undocumented = [e for key, e in in_code.items() if key not in documented
                        and not any(d[0] == key[0] and d[1].endswith(key[1]) for d in documented)]
        stale = [d for d in documented if in_code and d not in in_code
                 and not any(d[0] == k[0] and d[1].endswith(k[1]) for k in in_code)]
        issues = 0
        if undocumented:
            issues += 1
            result.add(Severity.LOW, f"{len(undocumented)} endpoint(s) are missing from the API documentation",
                       "These routes exist in code but not in the OpenAPI description.",
                       "Add them to the description or mark them as internal.", undocumented[0].file, undocumented[0].line,
                       ", ".join(f"{e.method} {e.path}" for e in undocumented[:12]), "api.docs")
        if stale and len(stale) < len(documented):
            issues += 1
            result.add(Severity.INFO, f"{len(stale)} documented endpoint(s) were not found in code",
                       "They may be generated dynamically, or the documentation may be stale.",
                       "Confirm these endpoints still exist.", evidence=", ".join(f"{m} {p}" for m, p in sorted(stale)[:12]),
                       rule="api.docs")
        if missing_ops:
            issues += 1
            result.add(Severity.LOW, f"{missing_ops} documented operation(s) declare no responses",
                       "Without response definitions, clients cannot know what to expect.",
                       "Document at least the success response and common errors.", rule="api.docs")
        result.metrics["Documented operations"] = len(documented)
        result.test("API documentation validation", Status.PASSED if issues == 0 else Status.WARNING,
                    f"{len(documented)} documented operation(s) in {source}; {len(undocumented)} undocumented route(s)")

    def _methods(self, ctx, result, target, endpoints, headers) -> None:
        paths: dict[str, set[str]] = {}
        for e in endpoints:
            paths.setdefault(e.path, set()).add(e.method)
        bad = accepted = checked = 0
        for path in list(paths)[:25]:
            ctx.check()
            resp = target.request("COOPERQA", sample_path(path), headers=headers)
            if resp is None:
                continue
            checked += 1
            if resp.status_code >= 500 and resp.status_code != 501:
                bad += 1
                result.add(Severity.MEDIUM, f"Unknown HTTP method causes a server error on {path}",
                           f"An unsupported method returned HTTP {resp.status_code} instead of 405 Method Not Allowed.",
                           "Reject unsupported methods with 405 and an Allow header.",
                           evidence=f"COOPERQA {path} -> {resp.status_code}", rule="api.method")
            elif resp.status_code < 300:
                accepted += 1
        if accepted:
            result.add(Severity.LOW, f"{accepted} path(s) accept arbitrary HTTP methods",
                       "A made-up HTTP method received a success response, so method restrictions are not enforced.",
                       "Register handlers per method and reject everything else with 405.", rule="api.method")
        if checked:
            result.test("HTTP method validation", Status.FAILED if bad else Status.WARNING if accepted else Status.PASSED,
                        f"{checked} path(s) probed with an unsupported method: {bad} server error(s), {accepted} accepted")
        else:
            result.test("HTTP method validation", Status.NOT_TESTED, "No path could be probed")

    def _parameters(self, ctx, result, target, gets, headers) -> None:
        bad = checked = 0
        for e in gets[:25]:
            ctx.check()
            probes = [(e.path + "?limit=-1&page=abc&offset=99999999999&sort=%00", "invalid query values")]
            if has_params(e.path):
                probes.append((sample_path(e.path, "not-a-valid-id-%21%21"), "an invalid path parameter"))
            for url, what in probes:
                resp = target.request("GET", sample_path(url), headers=headers)
                if resp is None:
                    continue
                checked += 1
                if resp.status_code >= 500:
                    bad += 1
                    leak = bool(LEAK_RX.search(resp.text[:5000]))
                    result.add(Severity.HIGH if leak else Severity.MEDIUM, f"Unhandled input on GET {e.path}",
                               f"Sending {what} produced HTTP {resp.status_code}" +
                               (" and exposed a stack trace." if leak else ". Invalid input should be rejected with 400/422."),
                               "Validate parameter types and ranges before using them.", e.file, e.line,
                               f"GET {url.split('?')[0]}... -> {resp.status_code}", "api.params")
        if checked:
            result.test("Request parameter validation", bad == 0, f"{checked} invalid request(s) sent, {bad} caused a server error")
        else:
            result.test("Request parameter validation", Status.NOT_TESTED, "No GET endpoint available to probe")
