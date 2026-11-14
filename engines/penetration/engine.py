"""E. Authorized Penetration Testing - controlled, non-destructive probes against a system the user owns."""
from __future__ import annotations

import re
import time
import uuid

from adapters.base_adapter import has_params, sample_path
from core.models import EngineResult, Severity, Status
from engines.base_engine import BaseEngine, EngineContext
from engines.common import LEAK_RX, SQL_ERROR_RX, Target, all_endpoints, get_auth, get_target, short

# (path, content signature, severity, title)
EXPOSURES = [
    ("/.env", r"^\s*[A-Z][A-Z0-9_]+\s*=", Severity.CRITICAL, "Environment file is downloadable"),
    ("/.git/config", r"\[core\]", Severity.CRITICAL, "Git repository is exposed"),
    ("/.git/HEAD", r"^ref: refs/", Severity.CRITICAL, "Git repository is exposed"),
    ("/actuator/env", r"propertySources|activeProfiles", Severity.CRITICAL, "Spring Actuator env endpoint is public"),
    ("/actuator/heapdump", r"", Severity.CRITICAL, "Spring Actuator heap dump is public"),
    ("/actuator", r"_links", Severity.MEDIUM, "Spring Actuator index is public"),
    ("/actuator/mappings", r"dispatcherServlet|mappings", Severity.MEDIUM, "Spring Actuator mappings are public"),
    ("/phpinfo.php", r"PHP Version", Severity.HIGH, "phpinfo() page is public"),
    ("/server-status", r"Apache Server Status", Severity.MEDIUM, "Apache server-status is public"),
    ("/telescope", r"Telescope", Severity.HIGH, "Laravel Telescope is public"),
    ("/_debugbar/open", r"\{|\[", Severity.HIGH, "Laravel Debugbar is public"),
    ("/storage/logs/laravel.log", r"\[\d{4}-\d{2}-\d{2}", Severity.HIGH, "Application log file is downloadable"),
    ("/__debug__/", r"djdt|Django Debug Toolbar", Severity.HIGH, "Django Debug Toolbar is public"),
    ("/web.config", r"<configuration", Severity.HIGH, "web.config is downloadable"),
    ("/appsettings.json", r"\"ConnectionStrings\"|\"Logging\"", Severity.CRITICAL, "appsettings.json is downloadable"),
    ("/config.json", r"\{", Severity.MEDIUM, "config.json is downloadable"),
    ("/package.json", r"\"dependencies\"", Severity.LOW, "package.json is downloadable"),
    ("/composer.json", r"\"require\"", Severity.LOW, "composer.json is downloadable"),
    ("/docker-compose.yml", r"services:", Severity.MEDIUM, "docker-compose.yml is downloadable"),
    ("/backup.sql", r"CREATE TABLE|INSERT INTO", Severity.CRITICAL, "Database backup is downloadable"),
    ("/dump.sql", r"CREATE TABLE|INSERT INTO", Severity.CRITICAL, "Database dump is downloadable"),
    ("/backup.zip", r"^PK", Severity.HIGH, "Backup archive is downloadable"),
    ("/.DS_Store", r"Bud1", Severity.LOW, ".DS_Store file is exposed"),
    ("/elmah.axd", r"Error Log for", Severity.HIGH, "ELMAH error log is public"),
    ("/graphql?query=%7B__schema%7Btypes%7Bname%7D%7D%7D", r"__schema", Severity.LOW, "GraphQL introspection is enabled"),
    ("/swagger-ui.html", r"swagger", Severity.INFO, "API documentation UI is public"),
    ("/swagger/index.html", r"swagger", Severity.INFO, "API documentation UI is public"),
    ("/docs", r"swagger-ui|redoc", Severity.INFO, "API documentation UI is public"),
    ("/admin/", r"<form[^>]*>|login", Severity.INFO, "Administrative interface is reachable"),
    ("/h2-console", r"H2 Console", Severity.HIGH, "H2 database console is public"),
    ("/metrics", r"^# (HELP|TYPE) ", Severity.LOW, "Metrics endpoint is public"),
    ("/debug/pprof/", r"Types of profiles", Severity.HIGH, "Go pprof debug endpoint is public"),
    ("/trace.axd", r"Application Trace", Severity.HIGH, "ASP.NET trace is public"),
]
FIXES = "Remove the file from the web root or block the path at the server/proxy, and rotate any secret it contained."


class PenetrationEngine(BaseEngine):
    id = "penetration"
    name = "Authorized Penetration Testing"
    category = "Security"
    description = "Controlled probes: exposed endpoints, access-control bypass, injection, XSS, redirects, traversal."
    needs_target = True

    def run(self, ctx: EngineContext, result: EngineResult) -> None:
        if not ctx.config.pentest_authorized:
            result.not_tested("Penetration testing requires explicit confirmation that you are authorized to test the "
                              "target. Tick the authorization box in Testing Configuration to enable it.")
            return
        self._static_exposure(ctx, result)
        state, target = get_target(ctx)
        if state != "ok":
            result.limit("Active probing was not performed because no reachable target URL was provided; only the "
                         "static endpoint-exposure analysis ran.")
            result.inconclusive("No reachable target URL was provided, so only the static endpoint-exposure analysis ran."
                                if state != "unreachable" else
                                f"The target {ctx.config.target_url} did not respond; only static exposure analysis ran.")
            return
        ctx.log(f"Authorized penetration test against {target.base} (non-destructive probes only).")
        self.headers = get_auth(ctx).headers  # authenticated probes reach more code when credentials were supplied
        marker = uuid.uuid4().hex[:8]
        baseline = target.request("GET", f"/cooper-qa-{marker}-baseline")
        self.baseline_body = baseline.text[:2000] if baseline is not None else ""
        self.baseline_status = baseline.status_code if baseline is not None else 404

        steps = [self._exposed_paths, self._methods, self._injection, self._xss, self._redirect, self._traversal,
                 self._errors_and_listing, self._rate_limit]
        for i, step in enumerate(steps):
            ctx.check()
            step(ctx, result, target)
            ctx.progress(int(100 * (i + 1) / (len(steps) + 1)))
        if ctx.config.run_zap:
            self._zap(ctx, result, target)
        result.metrics["HTTP requests sent"] = target.requests
        result.limit("Probes are deliberately non-destructive: GET requests with harmless markers, no exploitation, "
                     "no data modification and no denial-of-service traffic. A clean result is not proof of security.")
        result.limit("Business-logic flaws, stored XSS, blind injection and authenticated attack paths need manual "
                     "testing by a security professional.")

    # ------------------------------------------------------------------
    def _static_exposure(self, ctx: EngineContext, result: EngineResult) -> None:
        endpoints = ctx.endpoints
        sensitive = [e for e in endpoints if re.search(r"admin|internal|debug|actuator|manage|backup|export|config|"
                                                       r"users?(/|$)|secret|token|upload", e.path, re.I) and e.protected is False]
        result.metrics["Endpoints in code"] = len(endpoints)
        result.metrics["Sensitive-looking endpoints without a guard"] = len(sensitive)
        if sensitive:
            result.add(Severity.MEDIUM, f"{len(sensitive)} sensitive-looking endpoint(s) have no visible access control",
                       "The path suggests administrative or sensitive data, and no authentication guard was found in code.",
                       "Confirm each endpoint requires authentication and the right role.",
                       sensitive[0].file, sensitive[0].line, ", ".join(f"{e.method} {e.path}" for e in sensitive[:12]),
                       "pentest.exposure")
        result.test("Endpoint exposure analysis", Status.WARNING if sensitive else Status.PASSED,
                    f"{len(endpoints)} endpoint(s) reviewed, {len(sensitive)} sensitive without a visible guard")

    def _is_baseline(self, resp) -> bool:
        """SPA catch-alls and custom 404 pages answer 200 for everything; ignore those."""
        return resp.status_code == self.baseline_status and resp.text[:2000] == self.baseline_body

    def _exposed_paths(self, ctx, result, target: Target) -> None:
        hits = 0
        seen_titles = set()
        for path, signature, severity, title in EXPOSURES:
            ctx.check()
            resp = target.request("GET", path)
            if resp is None or resp.status_code != 200 or self._is_baseline(resp):
                continue
            body = resp.text[:4000]
            if signature and not re.search(signature, body, re.I | re.M):
                continue
            if title in seen_titles:
                continue
            seen_titles.add(title)
            if severity != Severity.INFO:
                hits += 1
            result.add(severity, title, f"GET {path} returned HTTP 200 with recognisable content to an anonymous request.",
                       FIXES if severity != Severity.INFO else "Restrict access in production if the API is not public.",
                       evidence=f"GET {path} -> 200 ({len(resp.content)} bytes)", rule="pentest.exposed-path")
        result.test("Sensitive files and debug endpoints", hits == 0, f"{len(EXPOSURES)} paths probed, {hits} exposed")

    def _methods(self, ctx, result, target: Target) -> None:
        trace = target.request("TRACE", "/")
        enabled = trace is not None and trace.status_code == 200 and "TRACE" in trace.text[:300]
        if enabled:
            result.add(Severity.LOW, "HTTP TRACE is enabled", "TRACE echoes request headers and can aid cross-site tracing.",
                       "Disable the TRACE method on the server.", rule="pentest.trace")
        options = target.request("OPTIONS", "/")
        allow = options.headers.get("allow", "") if options is not None else ""
        if allow:
            result.metrics["Allow header on /"] = allow
        result.test("Dangerous HTTP methods", not enabled, "TRACE enabled" if enabled else "TRACE is not enabled")

    def _gets(self, ctx) -> list:
        return [e for e in all_endpoints(ctx) if e.method == "GET"][:25]

    def _injection(self, ctx, result, target: Target) -> None:
        hits = probes = 0
        for e in self._gets(ctx):
            ctx.check()
            urls = [sample_path(e.path) + "?id=1'&q=1'&search=1'&name=1'"]
            if has_params(e.path):
                urls.append(sample_path(e.path, "1'"))
            for url in urls:
                resp = target.request("GET", url, headers=self.headers)
                if resp is None:
                    continue
                probes += 1
                m = SQL_ERROR_RX.search(resp.text[:8000])
                if m:
                    hits += 1
                    result.add(Severity.CRITICAL, f"SQL injection indicator on GET {e.path}",
                               "A single quote in the request produced a database error message, which means input "
                               "reaches the SQL statement unescaped.",
                               "Use parameterised queries for every value and return generic error messages.",
                               e.file, e.line, short(m.group(0), 120), "pentest.sqli")
                    break
        result.test("SQL injection (error-based probe)", hits == 0, f"{probes} probe(s), {hits} database error(s) triggered")

    def _xss(self, ctx, result, target: Target) -> None:
        marker = f"cqa{uuid.uuid4().hex[:6]}"
        payload = f"<{marker}\"'>"
        hits = probes = 0
        for e in self._gets(ctx):
            ctx.check()
            resp = target.request("GET", sample_path(e.path), params={k: payload for k in ("q", "search", "name", "message", "id")}, headers=self.headers)
            if resp is None:
                continue
            probes += 1
            if payload in resp.text and "html" in resp.headers.get("content-type", "").lower():
                hits += 1
                result.add(Severity.HIGH, f"Reflected XSS indicator on GET {e.path}",
                           "Input is echoed into an HTML response without escaping, so injected markup would execute in a visitor's browser.",
                           "HTML-escape all output and set a Content-Security-Policy.", e.file, e.line,
                           f"Marker <{marker}\"'> reflected unescaped", "pentest.xss")
        result.test("Reflected cross-site scripting", hits == 0, f"{probes} probe(s), {hits} unescaped reflection(s)")

    def _redirect(self, ctx, result, target: Target) -> None:
        evil = "https://cooper-qa-redirect.invalid/"
        hits = 0
        candidates = ["/"] + [sample_path(e.path) for e in self._gets(ctx)
                              if re.search(r"login|logout|redirect|return|callback|auth|sso|goto|next", e.path, re.I)][:8]
        for path in candidates:
            ctx.check()
            resp = target.request("GET", path, params={k: evil for k in ("next", "url", "redirect", "redirect_uri", "return", "returnUrl", "continue")})
            if resp is not None and 300 <= resp.status_code < 400 and resp.headers.get("location", "").startswith(evil):
                hits += 1
                result.add(Severity.MEDIUM, f"Open redirect on {path}",
                           "The application redirects to an arbitrary external URL taken from a query parameter.",
                           "Only allow relative redirect targets or an allow-list of hosts.",
                           evidence=f"Location: {resp.headers.get('location')}", rule="pentest.redirect")
        result.test("Open redirect", hits == 0, f"{len(candidates)} path(s) probed, {hits} redirect(s) to an external host")

    def _traversal(self, ctx, result, target: Target) -> None:
        hits = 0
        payloads = ["../../../../../../etc/passwd", "..\\..\\..\\..\\..\\..\\windows\\win.ini"]
        for e in self._gets(ctx)[:15]:
            ctx.check()
            for payload in payloads:
                resp = target.request("GET", sample_path(e.path), params={k: payload for k in ("file", "path", "filename", "name", "doc", "template")},
                                      headers=self.headers)
                if resp is not None and re.search(r"root:[x*]:0:0:|\[fonts\]|\[extensions\]", resp.text[:4000]):
                    hits += 1
                    result.add(Severity.CRITICAL, f"Path traversal on GET {e.path}",
                               "A ../ sequence in a parameter returned the contents of a system file.",
                               "Resolve paths and enforce that they stay inside an allowed directory.", e.file, e.line,
                               rule="pentest.traversal")
                    break
        result.test("Path traversal", hits == 0, f"{hits} system file disclosure(s)")

    def _errors_and_listing(self, ctx, result, target: Target) -> None:
        issues = 0
        resp = target.request("GET", "/%ff%fe%00cooper-qa")
        if resp is not None and LEAK_RX.search(resp.text[:8000]):
            issues += 1
            result.add(Severity.MEDIUM, "Verbose error page", "A malformed request returned a stack trace or framework debug page.",
                       "Disable debug mode and return generic error pages in production.",
                       evidence=short(LEAK_RX.search(resp.text[:8000]).group(0), 120), rule="pentest.verbose-error")
        for path in ("/", "/static/", "/uploads/", "/files/", "/assets/", "/public/", "/images/"):
            listing = target.request("GET", path)
            if listing is not None and listing.status_code == 200 and re.search(r"<title>Index of /|Directory listing for /", listing.text[:2000], re.I):
                issues += 1
                result.add(Severity.MEDIUM, f"Directory listing enabled on {path}", "Anyone can browse the files in this directory.",
                           "Disable automatic directory indexes.", rule="pentest.listing")
        result.test("Verbose errors and directory listings", issues == 0, f"{issues} issue(s)")

    def _rate_limit(self, ctx, result, target: Target) -> None:
        limited = False
        started = time.perf_counter()
        for _ in range(40):
            ctx.check()
            resp = target.request("GET", "/")
            if resp is not None and resp.status_code in (429, 503):
                limited = True
                break
        result.metrics["Burst of 40 requests (s)"] = round(time.perf_counter() - started, 2)
        if not limited:
            result.add(Severity.INFO, "No rate limiting observed", "40 rapid requests were all served without throttling.",
                       "Consider rate limiting at the application or gateway, especially on authentication and write endpoints.",
                       rule="pentest.rate-limit")
        result.test("Security control: rate limiting", Status.PASSED if limited else Status.WARNING,
                    "Throttling observed" if limited else "No throttling on a burst of 40 requests")

    def _zap(self, ctx, result, target: Target) -> None:
        image = "ghcr.io/zaproxy/zaproxy:stable"
        ok, message = ctx.exec.docker_available()
        if not ok or not ctx.exec.docker_image_present(image):
            result.limit("The OWASP ZAP baseline scan was requested but skipped: " +
                         (message if not ok else f"the image {image} is not present locally (docker pull {image})."))
            return
        ctx.log("Running OWASP ZAP baseline scan (passive)...")
        url = target.base.replace("localhost", "host.docker.internal").replace("127.0.0.1", "host.docker.internal")
        out_dir = ctx.exec.make_run_dir("zap")
        rc, out, timed_out = ctx.exec.docker_run(
            image, f"zap-baseline.py -t {url} -m 2 -J report.json -I", mounts=[(str(out_dir), "/zap/wrk", "rw")],
            network=True, workdir="/zap/wrk", timeout=600, on_line=lambda line: ctx.log("  " + line[:200]),
            extra_args=["--add-host", "host.docker.internal:host-gateway"])
        warnings = re.findall(r"^(WARN-NEW|FAIL-NEW): (.+?) \[(\d+)\]", out, re.M)
        for level, title, _rule in warnings[:25]:
            result.add(Severity.MEDIUM if level == "FAIL-NEW" else Severity.LOW, f"ZAP: {title}",
                       "Reported by the OWASP ZAP baseline (passive) scan.", "See the ZAP alert description for remediation.",
                       rule="pentest.zap")
        result.metrics["ZAP alerts"] = len(warnings)
        if timed_out:
            result.limit("The OWASP ZAP baseline scan timed out; partial alerts are shown.")
