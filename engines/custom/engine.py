"""Custom Tests - the user's own checks, added in the API Client and on the Custom Tests page.

* API checks: requests saved in the API Client with "include in assessment" ticked. They run in order,
  share variables (values extracted from one response can be used by the next request), and every assertion
  becomes a check with a diagnosis when it fails.
* Code tests: test files that passed validation. They are copied into the temporary project copy and run
  with the project's test framework inside the restricted container (network off while tests run).
"""
from __future__ import annotations

import httpx

from core import custom_tests, http_client
from core.models import EngineResult, Severity, Status
from engines.base_engine import BaseEngine, EngineContext
from engines.common import get_auth, get_target
from engines.unit_testing.parsers import parse_jest, parse_junit, parse_trx
from utils.security import redact


class CustomEngine(BaseEngine):
    id = "custom"
    name = "Custom Tests"
    category = "Custom Tests"
    description = "Your own API checks from the API Client and your own validated test files, run with the assessment."

    def run(self, ctx: EngineContext, result: EngineResult) -> None:
        api = list(ctx.config.custom_api or [])
        code = [t for t in ctx.config.custom_code or [] if t.valid and t.include]
        result.metrics["Custom API checks"] = len(api)
        result.metrics["Custom code tests"] = len(code)
        if not api and not code:
            result.not_tested("No custom tests were added. Build API checks in the API Client or write test files on "
                              "the Custom Tests page, then include them in the assessment.")
            return
        if api:
            self._api(ctx, result, api)
        ctx.progress(45)
        if code:
            self._code(ctx, result, code)

    # ------------------------------------------------------------------ API checks
    def _api(self, ctx: EngineContext, result: EngineResult, requests: list) -> None:
        env = dict(ctx.config.custom_env or {})
        if ctx.config.target_url.strip():
            env.setdefault("base_url", ctx.config.target_url.strip().rstrip("/"))
        if "token" not in env and ctx.config.target_url.strip():
            state, _target = get_target(ctx)
            session = get_auth(ctx) if state == "ok" else None
            if session is not None and session.token:
                env["token"] = session.token   # the run's login (memory only) feeds {{token}}
        with httpx.Client(timeout=ctx.config.request_timeout, verify=ctx.config.verify_tls, follow_redirects=False) as client:
            for i, req in enumerate(requests):
                ctx.check()
                resp = http_client.send(req, env, client=client)
                assertions = req.assertions or [http_client.Assertion("status_lt", "", "400")]
                endpoint = f"{resp.method} {resp.url}"
                if resp.error:
                    result.test(f"[{req.name}] Request could be sent", False, resp.error, endpoint=endpoint,
                                assertion="the request is sent and answered", actual=resp.error)
                    continue
                outcomes = http_client.evaluate(assertions, resp)
                http_client.extract(req.extract, resp, env)
                ctx.log(f"  {req.name}: {resp.status or resp.error[:80]} ({resp.elapsed_ms:.0f} ms)")
                for o in outcomes:
                    result.test(f"[{req.name}] {o.message}", o.passed, f"{endpoint} -> "
                                + (f"HTTP {resp.status}" if not resp.error else resp.error) + f"; actual: {o.actual}",
                                resp.elapsed_ms, endpoint=endpoint, assertion=o.message, expected=o.assertion.expected,
                                actual=o.actual, status_code=resp.status or None, body=redact(resp.text[:1500]))
                if resp.status >= 500:
                    result.add(Severity.MEDIUM, f"Server error on {req.name}", f"{endpoint} returned HTTP {resp.status}.",
                               "Open the Diagnosis for this check and the server log.", rule="custom.server-error",
                               evidence=redact(resp.text[:200]))
                ctx.progress(int(40 * (i + 1) / len(requests)))

    # ------------------------------------------------------------------ code tests
    def _code(self, ctx: EngineContext, result: EngineResult, tests: list) -> None:
        if not ctx.config.use_docker:
            for t in tests:
                result.test(f"[{t.name}] {t.filename}", Status.NOT_TESTED, "Container isolation is switched off")
            result.limit("Custom code tests were not run: they only ever run inside an isolated container.")
            return
        ok, message = ctx.exec.docker_available(refresh=True)
        plan = ctx.adapter.test_plan(ctx.fs) if ok else None
        if not ok or plan is None:
            reason = message if not ok else f"The {ctx.adapter.name} adapter has no container test plan"
            for t in tests:
                result.test(f"[{t.name}] {t.filename}", Status.NOT_TESTED, reason)
            result.limit("Custom code tests were validated but not executed: " + reason)
            return
        out_dir = ctx.exec.make_run_dir("custom_out")
        volume = ctx.exec.create_volume()
        mounts = [(str(ctx.project.root), "/work", "rw"), (str(out_dir), "/out", "rw")]
        log = lambda line: ctx.log("  " + redact(line)[:300])  # noqa: E731
        if ctx.config.allow_network_install:
            rc, out, _ = ctx.exec.docker_run(plan.image, plan.install_cmd, mounts=mounts, volumes=[(volume, "/deps")],
                                             network=True, env=plan.env, timeout=900, on_line=log)
            if rc != 0:
                result.inconclusive("Dependencies could not be installed for the custom tests. " + redact(out[-300:]))
                return
        for i, t in enumerate(tests):
            ctx.check()
            path, selector = custom_tests.place(t, ctx.project.root)
            cmd = custom_tests.command(t, selector, ctx.project.root, i)
            ctx.log(f"Running custom test {t.filename} ...")
            rc, out, timed_out = ctx.exec.docker_run(plan.image, cmd, mounts=mounts, volumes=[(volume, "/deps")],
                                                     network=False, env=plan.env, timeout=600, on_line=log)
            cases = []
            for report in list(out_dir.glob(f"custom_{i}.xml")) + [p for g in plan.junit_globs for p in ctx.project.root.glob(g)
                                                                     if t.filename.rsplit(".", 1)[0] in p.name]:
                cases += parse_junit(report)
            for report in out_dir.glob(f"custom_{i}.trx"):
                cases += parse_trx(report)
            for report in out_dir.glob(f"jest_custom_{i}.json"):
                cases += parse_jest(report)
            if cases:
                for c in cases:
                    c.name = f"[{t.name}] {c.name}"
                    c.context = {"endpoint": t.filename, "assertion": "test passes", "actual": c.status.value,
                                 "body": redact(c.detail)[:1500]}
                result.tests += cases
            else:
                status = Status.PASSED if rc == 0 and not timed_out else Status.FAILED
                result.test(f"[{t.name}] {t.filename}", status,
                            "timed out" if timed_out else f"exit code {rc}", endpoint=t.filename,
                            assertion="test file passes", body=redact(out[-1500:]))
            try:
                path.unlink()
            except OSError:
                pass
        result.limit("Custom code tests ran inside the restricted container with networking disabled.")
