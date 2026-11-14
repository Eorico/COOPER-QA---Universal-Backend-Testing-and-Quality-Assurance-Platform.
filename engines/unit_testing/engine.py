"""C. Unit Testing - runs the project's own tests inside a restricted container."""
from __future__ import annotations

import re

from core.models import EngineResult, Severity, Status
from core.project_scanner import file_ext
from engines.base_engine import BaseEngine, EngineContext
from engines.unit_testing.parsers import parse_coverage, parse_jest, parse_junit, parse_text_summary, parse_trx
from utils.security import redact

LOW_COVERAGE = 60.0


class UnitTestingEngine(BaseEngine):
    id = "unit_testing"
    name = "Unit Testing"
    category = "Unit Testing"
    description = "Executes existing unit tests in an isolated container, collects coverage and finds untested components."

    def run(self, ctx: EngineContext, result: EngineResult) -> None:
        tests = ctx.project.test_files
        result.metrics["Test files"] = len(tests)
        ctx.log(f"Found {len(tests)} test file(s).")
        self._untested_components(ctx, result)
        ctx.progress(10)
        if not tests:
            result.add(Severity.HIGH, "The project has no unit tests",
                       "No test files were found, so no behaviour is verified automatically.",
                       "Add unit tests, starting with services and other business logic.", rule="unit.none")
            result.test("Unit tests present", False, "No test files found")
            return
        result.test("Unit tests present", True, f"{len(tests)} test file(s)")

        if not ctx.config.use_docker:
            self._not_executed(result, "Container isolation was switched off in Testing Configuration.")
            return
        ok, message = ctx.exec.docker_available(refresh=True)
        if not ok:
            self._not_executed(result, message)
            return
        plan = ctx.adapter.test_plan(ctx.fs)
        if plan is None:
            self._not_executed(result, f"The {ctx.adapter.name} adapter has no containerised test plan for this project layout.")
            return
        for note in plan.notes:
            result.limit(note)

        out_dir = ctx.exec.make_run_dir("unit_out")
        volume = ctx.exec.create_volume()
        mounts = [(str(ctx.project.root), "/work", "rw"), (str(out_dir), "/out", "rw")]
        log = lambda line: ctx.log("  " + redact(line)[:300])  # noqa: E731

        if ctx.config.allow_network_install:
            ctx.log(f"Preparing dependencies in {plan.image} (network enabled for this step only)...")
            rc, out, timed_out = ctx.exec.docker_run(plan.image, plan.install_cmd, mounts=mounts, volumes=[(volume, "/deps")],
                                                     network=True, env=plan.env, timeout=900, on_line=log)
            ctx.check()
            if rc != 0:
                reason = "timed out" if timed_out else f"exited with code {rc}"
                result.test("Dependency installation", Status.INCONCLUSIVE, f"Install step {reason}")
                result.inconclusive(f"Dependencies could not be installed in the container ({reason}), so the tests "
                                    "were not executed. Last output: " + redact(out[-400:]))
                return
            result.test("Dependency installation", True, "Dependencies installed inside the container")
        else:
            result.limit("Network access during dependency installation was disabled; tests ran with only what the "
                         "base image provides.")
        ctx.progress(55)

        ctx.log("Running tests with networking disabled...")
        rc, out, timed_out = ctx.exec.docker_run(plan.image, plan.test_cmd, mounts=mounts, volumes=[(volume, "/deps")],
                                                 network=False, env=plan.env, timeout=900, on_line=log)
        ctx.check()
        ctx.progress(85)
        if timed_out:
            result.add(Severity.MEDIUM, "Test run exceeded the time limit", "The suite did not finish within 15 minutes.",
                       "Look for hanging tests or tests waiting on unavailable services.", rule="unit.timeout")

        cases = []
        for path in list(out_dir.rglob("*.xml")) + [p for g in plan.junit_globs for p in ctx.project.root.glob(g)]:
            if path.name.startswith("coverage") or "cobertura" in path.name or "jacoco" in path.name.lower():
                continue
            cases += parse_junit(path)
        for path in out_dir.rglob("*.trx"):
            cases += parse_trx(path)
        for path in out_dir.rglob("jest.json"):
            cases += parse_jest(path)

        if cases:
            failed = [c for c in cases if c.status == Status.FAILED]
            passed = [c for c in cases if c.status == Status.PASSED]
            result.tests += failed + passed[:300]
            result.metrics.update({"Tests executed": len(cases), "Tests passed": len(passed), "Tests failed": len(failed),
                                   "Tests skipped": len(cases) - len(passed) - len(failed)})
            for c in failed[:20]:
                result.add(Severity.HIGH, f"Failing test: {c.name[-110:]}", redact(c.detail) or "The test failed.",
                           "Fix the code or the test so the suite passes.", rule="unit.failed")
        else:
            summary = parse_text_summary(out)
            if summary:
                passed_n, failed_n = summary
                result.metrics.update({"Tests executed": passed_n + failed_n, "Tests passed": passed_n, "Tests failed": failed_n})
                result.test("Test suite", failed_n == 0, f"{passed_n} passed, {failed_n} failed (from runner output)")
                if failed_n:
                    result.add(Severity.HIGH, f"{failed_n} failing test(s)", "Runner output: " + redact(out[-600:]),
                               "Fix the code or the tests so the suite passes.", rule="unit.failed")
            elif rc == 0:
                result.test("Test suite", True, "Runner exited successfully; no per-test report was produced")
            else:
                result.test("Test suite", Status.INCONCLUSIVE, f"Runner exited with code {rc} and produced no report")
                result.inconclusive("The test command failed before producing results. This usually means the tests "
                                    "need services (database, cache) that are not available in the isolated "
                                    "container. Last output: " + redact(out[-500:]))
                return

        coverage, per_file = None, {}
        for path in list(out_dir.rglob("*.xml")) + [p for g in plan.coverage_globs for p in ctx.project.root.glob(g)]:
            pct, files = parse_coverage(path)
            if pct is not None:
                coverage, per_file = pct, files
                break
        if coverage is None:
            result.test("Coverage collected", Status.NOT_TESTED, "No coverage report was produced")
            result.limit("Test coverage could not be collected for this project.")
        else:
            result.metrics["Line coverage %"] = coverage
            result.test("Coverage collected", True, f"{coverage}% line coverage")
            status = Status.PASSED if coverage >= 80 else Status.WARNING if coverage >= LOW_COVERAGE else Status.FAILED
            result.test("Coverage threshold (80%)", status, f"{coverage}%")
            weak = sorted(((p, f) for f, p in per_file.items() if p < LOW_COVERAGE and not ctx.adapter.is_test_file(f)))[:15]
            if weak:
                result.add(Severity.MEDIUM if coverage < LOW_COVERAGE else Severity.LOW,
                           f"{len(weak)} component(s) below {int(LOW_COVERAGE)}% coverage",
                           "These files are largely unexercised by the test suite.",
                           "Add tests for the uncovered branches, starting with the lowest-covered files.",
                           weak[0][1], 0, ", ".join(f"{f.rsplit('/', 1)[-1]} ({p}%)" for p, f in weak), "unit.coverage")
        result.limit("Tests ran without network access and without external services; integration tests that need "
                     "a database or other services are expected to fail or be skipped.")

    def _not_executed(self, result: EngineResult, reason: str) -> None:
        result.test("Test execution", Status.NOT_TESTED, reason)
        result.inconclusive(f"Tests were found but not executed: {reason} Project code is never run outside an "
                            "isolated container.")
        result.limit("Unit tests were not executed and coverage was not collected. " + reason)

    def _untested_components(self, ctx: EngineContext, result: EngineResult) -> None:
        """Static estimate: which controllers/services/repositories/models are never mentioned by a test."""
        tests = ctx.project.test_files
        corpus = "\n".join(ctx.fs.text(t) for t in tests[:400]).lower()
        names = " ".join(t.rsplit("/", 1)[-1].lower() for t in tests)
        components, untested = [], []
        seen = set()
        for layer in ("services", "controllers", "repositories", "models", "middleware", "authentication"):
            for rel in ctx.project.layers.get(layer, []):
                if rel in seen or file_ext(rel) not in ctx.adapter.source_exts:
                    continue
                seen.add(rel)
                stem = rel.rsplit("/", 1)[-1].rsplit(".", 1)[0]
                if stem.lower() in ("__init__", "index", "main", "app", "urls", "apps", "admin", "program", "startup"):
                    continue
                components.append(rel)
                key = re.sub(r"[._\-]", "", stem.lower())
                if stem.lower() not in corpus and key not in names.replace("_", "").replace("-", "").replace(".", ""):
                    untested.append(rel)
        result.metrics["Components"] = len(components)
        result.metrics["Components without a test reference"] = len(untested)
        if components and untested and tests:
            share = len(untested) / len(components)
            result.add(Severity.MEDIUM if share > 0.5 else Severity.LOW,
                       f"{len(untested)} of {len(components)} components are not referenced by any test",
                       "No test file imports or names these components, so they are probably untested.",
                       "Add tests for these components; prioritise services and authentication code.",
                       untested[0], 0, ", ".join(u.rsplit("/", 1)[-1] for u in untested[:15]), "unit.untested")
