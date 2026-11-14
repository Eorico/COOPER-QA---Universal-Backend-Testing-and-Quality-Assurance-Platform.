"""D. Functional Testing - behaviour of the running application."""
from __future__ import annotations

import uuid

from adapters.base_adapter import sample_path
from core.models import EngineResult, Severity, Status
from engines.base_engine import BaseEngine, EngineContext
from engines.common import LEAK_RX, all_endpoints, get_auth, require_target, short

HEALTH_PATHS = ["/health", "/healthz", "/actuator/health", "/api/health", "/status", "/ping", "/ready", "/live"]


class FunctionalEngine(BaseEngine):
    id = "functional"
    name = "Functional Testing"
    category = "Functional Testing"
    description = "Exercises the running application: workflows, responses, request/response structure and unexpected behaviour."
    needs_target = True

    def run(self, ctx: EngineContext, result: EngineResult) -> None:
        target = require_target(ctx, result, "functional testing")
        if not target:
            return
        endpoints = all_endpoints(ctx)
        auth = get_auth(ctx)
        headers = auth.headers

        root = target.request("GET", "/")
        result.test("Application responds", root is not None and root.status_code < 500,
                    f"GET / -> {root.status_code if root is not None else 'no response'}")

        health = next(((p, r) for p in HEALTH_PATHS if (r := target.request("GET", p)) is not None and r.status_code == 200), None)
        if health:
            result.test("Health endpoint", True, f"GET {health[0]} -> 200")
        else:
            result.test("Health endpoint", Status.WARNING, "No health endpoint answered 200")
            result.add(Severity.LOW, "No health-check endpoint", "None of the common health paths returned 200.",
                       "Expose a lightweight health endpoint for monitoring and orchestration.", rule="functional.health")
        ctx.progress(15)

        # --- response correctness on read endpoints -----------------------------------------
        gets = [e for e in endpoints if e.method == "GET"][:40]
        invalid_json = unstable = 0
        for i, e in enumerate(gets):
            ctx.check()
            path = sample_path(e.path)
            first = target.request("GET", path, headers=headers)
            if first is None:
                result.test(f"Read {e.path}", False, f"No response: {target.message[:100]}")
                continue
            ok = first.status_code < 500
            detail = f"HTTP {first.status_code}"
            if "json" in first.headers.get("content-type", "") and first.content:
                try:
                    first.json()
                except ValueError:
                    ok = False
                    invalid_json += 1
                    detail += ", body is not valid JSON despite a JSON content type"
                    result.add(Severity.MEDIUM, f"Invalid JSON returned by GET {e.path}",
                               "The response declares application/json but the body cannot be parsed.",
                               "Return a serialised JSON document, or the correct content type.",
                               e.file, e.line, short(first.text, 160), "functional.json")
            second = target.request("GET", path, headers=headers)
            if second is not None and second.status_code != first.status_code and 429 not in (first.status_code, second.status_code):
                unstable += 1
                detail += f", then HTTP {second.status_code} on an identical request"
            result.test(f"Read {e.path}", ok, detail)
            ctx.progress(15 + int(35 * (i + 1) / max(1, len(gets))))
        if unstable:
            result.add(Severity.MEDIUM, f"{unstable} endpoint(s) answer identical requests differently",
                       "Two identical GET requests returned different status codes.",
                       "Check for race conditions, flaky dependencies or state mutated by GET handlers.", rule="functional.unstable")
        if gets:
            result.test("Repeatable reads", unstable == 0, f"{unstable} endpoint(s) returned inconsistent status codes")

        # --- unexpected behaviour -----------------------------------------------------------
        missing = target.request("GET", f"/cooper-qa-missing-{uuid.uuid4().hex[:8]}")
        if missing is not None:
            if missing.status_code == 404:
                result.test("Unknown route returns 404", True, "HTTP 404")
            elif missing.status_code >= 500:
                result.test("Unknown route returns 404", False, f"HTTP {missing.status_code}")
                result.add(Severity.MEDIUM, "Unknown routes cause a server error",
                           f"A non-existent path returned HTTP {missing.status_code}.",
                           "Add a fallback route that returns 404.", rule="functional.404")
            else:
                result.test("Unknown route returns 404", Status.WARNING, f"HTTP {missing.status_code}")
                result.add(Severity.LOW, "Unknown routes do not return 404",
                           f"A non-existent path returned HTTP {missing.status_code}, which hides broken links and confuses clients.",
                           "Return 404 for routes that do not exist.", rule="functional.404")
            self._leak(result, missing, "an unknown route")

        writes = [e for e in endpoints if e.method in ("POST", "PUT", "PATCH")][:12]
        bad_input = 0
        for e in writes:
            ctx.check()
            resp = target.request(e.method, sample_path(e.path), content=b'{"cooper_qa": [unterminated',
                                  headers={**headers, "Content-Type": "application/json"})
            if resp is None:
                continue
            if resp.status_code >= 500:
                bad_input += 1
                result.add(Severity.MEDIUM, f"Malformed JSON crashes {e.method} {e.path}",
                           f"A syntactically invalid body returned HTTP {resp.status_code} instead of 400.",
                           "Reject unparseable bodies with 400 before they reach the handler.",
                           e.file, e.line, short(resp.text, 160), "functional.malformed")
            self._leak(result, resp, f"{e.method} {e.path} with malformed JSON")
        if writes:
            result.test("Malformed request bodies are rejected", bad_input == 0,
                        f"{len(writes)} write endpoint(s) probed, {bad_input} answered with a server error")
        ctx.progress(80)

        # --- workflow: sign in, then reach a protected resource -----------------------------------
        cfg = ctx.config
        if cfg.auth_login_path and cfg.auth_username:
            logged_in = bool(auth.token or auth.cookies)
            result.test("Workflow: sign in", logged_in,
                        "Login succeeded" if logged_in else "Login with the supplied credentials failed")
            protected = next((e for e in endpoints if e.method == "GET" and e.protected), None)
            if logged_in and protected:
                anon = target.request("GET", sample_path(protected.path))
                authed = target.request("GET", sample_path(protected.path), headers=headers, cookies=auth.cookies)
                if anon is not None and authed is not None:
                    works = authed.status_code < 400 or (anon.status_code in (401, 403) and authed.status_code == 404)
                    result.test("Workflow: access a protected resource after sign-in", works,
                                f"Anonymous -> {anon.status_code}, signed in -> {authed.status_code} on {protected.path}")
        else:
            result.test("Workflow: sign in", Status.NOT_TESTED, "No login path and credentials were supplied")
            result.limit("Multi-step workflows were not exercised because no login details were supplied.")
        result.metrics["Endpoints exercised"] = len(gets) + len(writes)
        result.metrics["HTTP requests sent"] = target.requests
        result.limit("Functional checks are generic. Business rules specific to this application (calculations, "
                     "state transitions) need purpose-written tests.")
        result.limit("Write endpoints only received deliberately malformed bodies, so no records were created or changed.")

    @staticmethod
    def _leak(result: EngineResult, resp, where: str) -> None:
        m = LEAK_RX.search(resp.text[:8000])
        if m and not any(f.rule == "functional.leak" for f in result.findings):
            result.add(Severity.MEDIUM, "Error responses expose internal details",
                       f"The response to {where} contains a stack trace or framework error page.",
                       "Return a generic error body in production and log details server-side.",
                       evidence=short(m.group(0), 120), rule="functional.leak")
