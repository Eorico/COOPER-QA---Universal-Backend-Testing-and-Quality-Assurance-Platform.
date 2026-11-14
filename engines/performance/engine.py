"""I. Performance Testing - response time, throughput, load, stress, resources, bottlenecks."""
from __future__ import annotations

import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from adapters.base_adapter import sample_path
from core.models import EngineResult, Severity, Status
from engines.base_engine import BaseEngine, EngineContext
from engines.common import USER_AGENT, Target, all_endpoints, get_auth, require_target

MAX_USERS = 200


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * pct / 100
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


class PerformanceEngine(BaseEngine):
    id = "performance"
    name = "Performance Testing"
    category = "Performance"
    description = "API response time, throughput, load and stress behaviour, resource consumption and bottlenecks."
    needs_target = True

    def run(self, ctx: EngineContext, result: EngineResult) -> None:
        target = require_target(ctx, result, "performance testing")
        if not target:
            return
        headers = get_auth(ctx).headers
        candidates = ["/"] + [sample_path(e.path) for e in all_endpoints(ctx) if e.method == "GET"]
        paths: list[str] = []
        for path in dict.fromkeys(candidates):
            if len(paths) >= 8:
                break
            resp = target.request("GET", path, headers=headers)
            if resp is not None and resp.status_code < 400:
                paths.append(path)
        if not paths:
            result.inconclusive("No GET endpoint answered successfully, so there was nothing to measure. Supply "
                                "credentials if the API requires authentication.")
            return

        # --- baseline response time per endpoint -----------------------------------------
        ctx.log(f"Measuring baseline response time on {len(paths)} endpoint(s)...")
        baseline: dict[str, float] = {}
        for path in paths:
            ctx.check()
            samples = [ms for resp, ms in (target.timed("GET", path, headers=headers) for _ in range(5)) if resp is not None]
            if samples:
                baseline[path] = statistics.mean(samples)
                result.test(f"Response time {path}", Status.PASSED if baseline[path] < 500 else Status.WARNING
                            if baseline[path] < 2000 else Status.FAILED, f"avg {baseline[path]:.0f} ms over 5 requests", baseline[path])
        overall = statistics.mean(baseline.values()) if baseline else 0
        result.metrics["Average response time (ms)"] = round(overall, 1)
        ctx.progress(20)

        monitor = _ResourceMonitor(target)
        monitor.start()
        users, duration = max(1, min(ctx.config.perf_users, MAX_USERS)), max(3, min(ctx.config.perf_duration, 120))
        ctx.log(f"Load test: {users} concurrent users for {duration}s...")
        load = self._load(ctx, target, paths, headers, users, duration)
        ctx.progress(60)
        result.metrics.update({
            "Load: concurrent users": users, "Load: duration (s)": duration, "Load: requests": load["count"],
            "Load: throughput (req/s)": load["rps"], "Load: p50 (ms)": load["p50"], "Load: p95 (ms)": load["p95"],
            "Load: p99 (ms)": load["p99"], "Load: error rate %": load["error_rate"],
        })
        result.test("Load test: error rate below 1%", load["error_rate"] < 1, f"{load['error_rate']}% of {load['count']} requests failed")
        result.test("Load test: p95 below 1000 ms", Status.PASSED if load["p95"] < 1000 else Status.WARNING if load["p95"] < 3000
                    else Status.FAILED, f"p95 {load['p95']} ms at {load['rps']} req/s")
        if load["error_rate"] >= 1:
            result.add(Severity.HIGH if load["error_rate"] >= 5 else Severity.MEDIUM, "Errors under normal load",
                       f"{load['error_rate']}% of requests failed with {users} concurrent users.",
                       "Check server logs for timeouts, connection-pool exhaustion or unhandled exceptions under concurrency.",
                       evidence=", ".join(f"{k}: {v}" for k, v in load["errors"].items()), rule="perf.errors")

        # --- stress: step the load up until the service degrades --------------------------------
        breaking = None
        stress_rows = []
        for factor in (2, 4):
            ctx.check()
            level = min(users * factor, MAX_USERS)
            if stress_rows and level == stress_rows[-1][0]:
                break
            ctx.log(f"Stress test: {level} concurrent users...")
            stage = self._load(ctx, target, paths, headers, level, max(3, duration // 2))
            stress_rows.append((level, stage))
            result.metrics[f"Stress {level} users: throughput (req/s)"] = stage["rps"]
            result.metrics[f"Stress {level} users: p95 (ms)"] = stage["p95"]
            result.metrics[f"Stress {level} users: error rate %"] = stage["error_rate"]
            if stage["error_rate"] >= 5 or (load["p95"] and stage["p95"] > max(5 * load["p95"], 3000)):
                breaking = level
                break
        ctx.progress(90)
        if breaking:
            result.add(Severity.MEDIUM, f"Service degrades at about {breaking} concurrent users",
                       "Error rate or latency rose sharply at this load level.",
                       "Profile the slowest endpoints, add caching or connection pooling, and scale the constrained resource.",
                       rule="perf.stress")
            result.test("Stress test", Status.WARNING, f"Degradation observed at {breaking} concurrent users")
        elif stress_rows:
            result.test("Stress test", True, f"Stable up to {stress_rows[-1][0]} concurrent users")
        usage = monitor.stop()
        if usage:
            result.metrics.update(usage)
            result.test("Resource consumption", Status.PASSED if usage["Peak CPU %"] < 90 else Status.WARNING,
                        f"peak CPU {usage['Peak CPU %']}%, peak memory {usage['Peak memory (MB)']} MB")
        else:
            result.test("Resource consumption", Status.NOT_TESTED, "The server process is not observable from this machine")
            result.limit("CPU and memory were not measured: the target is remote, or its process could not be "
                         "identified on this machine.")

        # --- bottlenecks ---------------------------------------------------------------------------
        slow = []
        if len(baseline) > 1:
            median = statistics.median(baseline.values())
            slow = [(p, ms) for p, ms in baseline.items() if ms > max(300, 2.5 * median)]
        for path, ms in sorted(slow, key=lambda x: -x[1])[:5]:
            result.add(Severity.MEDIUM if ms > 1000 else Severity.LOW, f"Performance bottleneck: GET {path}",
                       f"Average response time {ms:.0f} ms, well above the other endpoints.",
                       "Profile this endpoint: look for N+1 queries, missing indexes, unpaginated lists and blocking calls.",
                       rule="perf.bottleneck")
        result.test("Performance bottlenecks", Status.PASSED if not slow else Status.WARNING, f"{len(slow)} slow endpoint(s)")

        p95 = load["p95"]
        score = 100 if p95 < 200 else 90 if p95 < 500 else 75 if p95 < 1000 else 55 if p95 < 2000 else 30
        score -= min(40, load["error_rate"] * 4)
        score -= 10 if breaking else 0
        score -= min(15, 5 * len(slow))
        result.score = max(0.0, round(score, 1))
        result.summary = (f"{load['rps']} req/s at {users} users, p95 {p95} ms, {load['error_rate']}% errors"
                          + (f"; degrades near {breaking} users." if breaking else "."))
        result.limit("Load was generated from this machine with a built-in HTTP load generator against GET endpoints "
                     "only. Results depend on this machine and network and do not replace a dedicated load test.")

    def _load(self, ctx: EngineContext, target: Target, paths: list[str], headers: dict, users: int, duration: float) -> dict:
        stop = threading.Event()
        lock = threading.Lock()
        latencies: list[float] = []
        errors: dict[str, int] = {}
        deadline = time.monotonic() + duration

        def worker(offset: int) -> None:
            local_lat, local_err = [], {}
            with httpx.Client(timeout=ctx.config.request_timeout, verify=ctx.config.verify_tls,
                              headers={"User-Agent": USER_AGENT, **headers}) as client:
                i = offset
                while not stop.is_set() and time.monotonic() < deadline:
                    url = target.url(paths[i % len(paths)])
                    i += 1
                    started = time.perf_counter()
                    try:
                        resp = client.get(url)
                        local_lat.append((time.perf_counter() - started) * 1000)
                        if resp.status_code >= 500 or resp.status_code == 429:
                            local_err[f"HTTP {resp.status_code}"] = local_err.get(f"HTTP {resp.status_code}", 0) + 1
                    except httpx.HTTPError as exc:
                        name = type(exc).__name__
                        local_err[name] = local_err.get(name, 0) + 1
            with lock:
                latencies.extend(local_lat)
                for k, v in local_err.items():
                    errors[k] = errors.get(k, 0) + v

        started = time.monotonic()
        with ThreadPoolExecutor(max_workers=users) as pool:
            futures = [pool.submit(worker, n) for n in range(users)]
            while any(not f.done() for f in futures):
                if ctx.is_cancelled():
                    stop.set()
                time.sleep(0.2)
        ctx.check()
        elapsed = max(0.001, time.monotonic() - started)
        failed = sum(errors.values())
        total = len(latencies) + sum(v for k, v in errors.items() if not k.startswith("HTTP"))
        return {
            "count": total, "rps": round(total / elapsed, 1), "errors": errors,
            "error_rate": round(100 * failed / max(1, total), 2),
            "p50": round(percentile(latencies, 50), 1), "p95": round(percentile(latencies, 95), 1),
            "p99": round(percentile(latencies, 99), 1),
        }


class _ResourceMonitor:
    """Samples CPU and memory of the local process listening on the target port (best effort)."""

    def __init__(self, target: Target) -> None:
        self.proc = None
        self.samples: list[tuple[float, float]] = []
        self._stop = threading.Event()
        self._thread = None
        if not target.is_local:
            return
        try:
            import psutil
            for conn in psutil.net_connections(kind="inet"):
                if conn.status == psutil.CONN_LISTEN and conn.laddr and conn.laddr.port == target.port and conn.pid:
                    self.proc = psutil.Process(conn.pid)
                    break
        except Exception:  # noqa: BLE001 - AccessDenied, missing psutil
            self.proc = None

    def start(self) -> None:
        if not self.proc:
            return

        def loop() -> None:
            try:
                self.proc.cpu_percent(None)
                while not self._stop.wait(0.5):
                    procs = [self.proc] + self.proc.children(recursive=True)
                    cpu = sum(p.cpu_percent(None) for p in procs)
                    mem = sum(p.memory_info().rss for p in procs) / 1024 / 1024
                    self.samples.append((cpu, mem))
            except Exception:  # noqa: BLE001 - process ended or access denied
                return

        self._thread = threading.Thread(target=loop, daemon=True)
        self._thread.start()

    def stop(self) -> dict:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        if not self.samples:
            return {}
        cpus, mems = [s[0] for s in self.samples], [s[1] for s in self.samples]
        return {"Peak CPU %": round(max(cpus), 1), "Average CPU %": round(statistics.mean(cpus), 1),
                "Peak memory (MB)": round(max(mems), 1), "Memory growth (MB)": round(mems[-1] - mems[0], 1)}
