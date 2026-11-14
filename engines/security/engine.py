"""B. Security Analyzer - configuration, headers, CORS, injection, data exposure, transport."""
from __future__ import annotations

import re

from core.models import EngineResult, Severity, Status
from engines.base_engine import BaseEngine, EngineContext
from engines.common import CODE, CS, JAVA, JS, PHP, PY, Rule, Target, get_target, run_rules

_SQL_CALL = r"(?:execute|executemany|query|raw|rawQuery|createQuery|createNativeQuery|prepareStatement|" \
            r"FromSqlRaw|ExecuteSqlRaw|SqlQuery|whereRaw|selectRaw|DB::(?:select|statement|raw|insert|update|delete)|" \
            r"mysqli_query|pg_query|\$\w+->query)"

INJECTION_RULES = [
    Rule("security.sqli-format", _SQL_CALL + r"\s*\(\s*(?:\w+\s*,\s*)?(?:f[\"']|[\"'][^\"'\n]*[\"']\s*(?:%|\.format\()|"
         r"[\"'][^\"'\n]*[\"']\s*\+\s*\w|`[^`\n]*\$\{|\"[^\"\n]*\{\$?\w|\$\"[^\"\n]*\{|\"[^\"\n]*\"\s*\.\s*\$)",
         Severity.HIGH, "SQL built by string concatenation",
         "Values are inserted directly into a SQL statement, which allows SQL injection.",
         "Use parameterised queries / bound parameters for every value.", CODE),
    Rule("security.sqli-concat", r"[\"'`]\s*(?:SELECT|INSERT INTO|UPDATE|DELETE FROM)\b[^\"'`\n]*\b(?:WHERE|VALUES|SET)\b[^\"'`\n]*"
         r"(?:[\"']\s*(?:\+|\.)\s*[\w$]|\$\{|\{\$?\w+\}|%s[\"']\s*%)", Severity.HIGH, "SQL built by string concatenation",
         "Values are inserted directly into a SQL statement, which allows SQL injection.",
         "Use parameterised queries / bound parameters for every value.", CODE),
    Rule("security.nosql", r"\$where\s*[\"']?\s*:|\.find\(\s*req\.(body|query)\s*\)|\.findOne\(\s*req\.(body|query)\s*\)",
         Severity.HIGH, "NoSQL query built from raw request data",
         "Passing request objects straight into a query lets clients inject operators such as $gt or $where.",
         "Pick and validate individual fields before building the query.", JS),
    Rule("security.xss", r"\.innerHTML\s*=|dangerouslySetInnerHTML|\|\s*safe\b|mark_safe\(|Html\.Raw\(|\{!!\s*\$",
         Severity.MEDIUM, "Unescaped HTML output", "Rendering unescaped data enables cross-site scripting.",
         "Escape output by default and sanitise any HTML that must be rendered.", None),
    Rule("security.path-traversal", r"(?:open|readFile(?:Sync)?|sendFile|send_file|File\.ReadAll\w+|new\s+File(?:InputStream)?|"
         r"file_get_contents|include|require)\s*\(\s*[^)\n]*(?:req\.(?:query|params|body)|request\.(?:args|GET|POST|query_params)|"
         r"\$_(?:GET|POST|REQUEST)|getParameter\()", Severity.HIGH, "File path built from request input",
         "A client can read arbitrary files with ../ sequences.",
         "Resolve the path and verify it stays inside an allowed directory, or map IDs to file names.", CODE),
    Rule("security.ssrf", r"(?:requests\.(?:get|post)|httpx\.(?:get|post)|axios\.(?:get|post)|fetch|urlopen|"
         r"file_get_contents|HttpClient\(\)\.GetAsync)\s*\(\s*(?:req\.(?:query|params|body)|request\.(?:args|GET|POST|json)|"
         r"\$_(?:GET|POST|REQUEST))", Severity.MEDIUM, "Outbound request to a client-supplied URL",
         "The server can be made to call internal services (SSRF).",
         "Validate the destination against an allow-list of hosts.", CODE),
    Rule("security.open-redirect", r"(?:redirect|sendRedirect|Redirect)\s*\(\s*(?:req\.(?:query|params|body)|"
         r"request\.(?:args|GET|POST)|\$_(?:GET|POST|REQUEST)|request\.getParameter)", Severity.MEDIUM,
         "Redirect to a client-supplied location", "Attackers can craft links on your domain that send users elsewhere.",
         "Only redirect to relative paths or an allow-list of hosts.", CODE),
]

EXPOSURE_RULES = [
    Rule("security.log-secret", r"(?:log(?:ger)?\.\w+|console\.(?:log|info|debug|error)|print(?:ln)?|System\.out\.print\w*|"
         r"Log::\w+|_logger\.\w+|error_log)\s*\([^)\n]*\b(password|passwd|secret|token|authorization|credit_?card|cvv|ssn)\b",
         Severity.MEDIUM, "Sensitive value written to logs", "Credentials and personal data end up in log files and log aggregators.",
         "Remove the value from the log statement or mask it.", CODE),
    Rule("security.stacktrace", r"\.printStackTrace\(\)|traceback\.format_exc\(\)\s*[,)}]|res\.(?:send|json)\([^)\n]*"
         r"(?:err|error|e)\.stack|return\s+[^\n]*(?:ex|e|exception)\.(?:StackTrace|ToString\(\))|"
         r"getTraceAsString\(\)", Severity.MEDIUM, "Stack trace may reach the client",
         "Stack traces reveal file paths, library versions and internal logic.",
         "Log the error server-side and return a generic message with a correlation ID.", CODE),
    Rule("security.password-in-response", r"(?:return|res\.json|jsonify|JsonResponse|Ok)\s*\(?[^\n]*\buser\b[^\n]*\bpassword\b",
         Severity.MEDIUM, "Response may include a password field",
         "Password hashes should never leave the server.", "Serialise through a DTO that omits credential fields.", CODE),
]

TRANSPORT_RULES = [
    Rule("security.verify-off", r"verify\s*=\s*False|rejectUnauthorized\s*:\s*false|ssl\._create_unverified_context|"
         r"CURLOPT_SSL_VERIFY(?:PEER|HOST)\s*,\s*(?:false|0)|ServerCertificateValidationCallback\s*[+]?=\s*[^;\n]*true|"
         r"TrustAllCert|ALLOW_ALL_HOSTNAME_VERIFIER|NoopHostnameVerifier|InsecureSkipVerify\s*:\s*true|verify_ssl\s*=\s*False",
         Severity.HIGH, "TLS certificate validation is disabled",
         "The connection can be intercepted without detection.", "Remove the override and trust proper CA certificates.", CODE),
    Rule("security.plain-http", r"[\"'`]http://(?!localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\]|host\.docker\.internal|"
         r"www\.w3\.org|schemas?\.|xmlns|json-schema\.org|maven\.apache\.org|example\.|java\.sun\.com|xml\.org|"
         r"www\.apache\.org|[\w\-]+:\d|[\w\-]+[\"'`/])[\w.\-]+\.[a-z]{2,}", Severity.LOW, "Plain HTTP URL in source",
         "Requests to this address are unencrypted and can be read or modified in transit.",
         "Use https:// for every external service.", CODE),
    Rule("security.weak-tls", r"SSLv2|SSLv3|TLSv1(?:\.0)?\b(?!\.[23])|PROTOCOL_TLSv1\b|SslProtocols\.(?:Ssl3|Tls\b|Tls11)|"
         r"minVersion\s*:\s*['\"]TLSv1(?:\.1)?['\"]", Severity.MEDIUM, "Outdated TLS/SSL protocol version",
         "SSLv3 and TLS 1.0/1.1 have known weaknesses.", "Require TLS 1.2 or newer.", CODE, 0),
]

CORS_RULES = [
    Rule("security.cors-header", r"Access-Control-Allow-Origin[\"']?\s*[,:]\s*[\"']\*[\"']", Severity.MEDIUM,
         "CORS header allows every origin", "Any website can read responses from this API in a visitor's browser.",
         "Return the specific allowed origin instead of '*'.", CODE + (".conf", ".config", ".xml", ".yml", ".yaml")),
    Rule("security.cors-annotation", r"@CrossOrigin(?:\s*$|\(\s*\)|\([^)]*origins\s*=\s*\"\*\")", Severity.MEDIUM,
         "@CrossOrigin allows every origin", "Any website can call these endpoints from a visitor's browser.",
         "Set origins to the exact front-end origins.", JAVA, re.M),
    Rule("security.cors-reflect", r"Access-Control-Allow-Origin[\"']?\s*,\s*(?:req\.headers\.origin|request\.headers\.get\(\s*[\"']origin)",
         Severity.HIGH, "CORS origin is reflected from the request",
         "Reflecting the Origin header is equivalent to allowing every origin, even with credentials.",
         "Compare the Origin against an allow-list before echoing it.", CODE),
]

HEADERS = [
    ("x-content-type-options", Severity.LOW, "X-Content-Type-Options header is missing",
     "Browsers may MIME-sniff responses into executable content.", "Send X-Content-Type-Options: nosniff."),
    ("content-security-policy", Severity.LOW, "Content-Security-Policy header is missing",
     "There is no second line of defence against XSS and data injection.", "Define a restrictive Content-Security-Policy."),
    ("referrer-policy", Severity.INFO, "Referrer-Policy header is missing",
     "Full URLs may leak to third-party sites.", "Send Referrer-Policy: strict-origin-when-cross-origin or stricter."),
]


class SecurityEngine(BaseEngine):
    id = "security"
    name = "Security Analyzer"
    category = "Security"
    description = "Security configuration, HTTP headers, CORS, injection patterns, data exposure and transport security."

    def run(self, ctx: EngineContext, result: EngineResult) -> None:
        groups = [
            ("Injection vulnerability patterns", INJECTION_RULES),
            ("Sensitive data exposure", EXPOSURE_RULES),
            ("Insecure communication", TRANSPORT_RULES),
            ("CORS configuration (code)", CORS_RULES),
        ]
        for i, (label, rules) in enumerate(groups):
            ctx.log(f"Static analysis: {label.lower()}...")
            before = len(result.findings)
            run_rules(ctx, result, rules)
            if label.startswith("CORS"):
                result.findings += [f for f in ctx.adapter_findings("security") if f.rule == "security.cors"]
            found = result.findings[before:]
            worst_high = any(f.severity in (Severity.CRITICAL, Severity.HIGH) for f in found)
            result.test(label, Status.FAILED if worst_high else Status.WARNING if found else Status.PASSED,
                        f"{len(found)} finding(s)")
            ctx.progress(15 * (i + 1))
        before = len(result.findings)
        result.findings += [f for f in ctx.adapter_findings("security") if f.rule != "security.cors"]
        found = result.findings[before:]
        result.test(f"{ctx.adapter.name} security configuration",
                    Status.WARNING if found else Status.PASSED, f"{len(found)} finding(s)")
        ctx.progress(70)

        state, target = get_target(ctx)
        if state == "ok":
            ctx.log("Inspecting live HTTP security headers and CORS behaviour...")
            self._live(ctx, result, target)
        else:
            result.test("HTTP security headers (live)", Status.NOT_TESTED, "No reachable target URL")
            result.test("CORS behaviour (live)", Status.NOT_TESTED, "No reachable target URL")
            result.limit("HTTP response headers and live CORS behaviour were not checked because no reachable "
                         "target URL was provided.")
        result.limit("Injection detection is pattern-based and does not trace data flow; it can miss issues and "
                     "can flag safe code.")

    def _live(self, ctx: EngineContext, result: EngineResult, target: Target) -> None:
        resp = target.request("GET", "/")
        if resp is None:
            return
        headers = {k.lower(): v for k, v in resp.headers.items()}
        before = len(result.findings)
        for name, severity, title, desc, fix in HEADERS:
            if name not in headers:
                result.add(severity, title, desc, fix, evidence=f"GET {target.base}/ -> {resp.status_code}", rule="security.header")
        if "x-frame-options" not in headers and "frame-ancestors" not in headers.get("content-security-policy", ""):
            result.add(Severity.LOW, "Clickjacking protection is missing",
                       "Neither X-Frame-Options nor a CSP frame-ancestors directive is sent.",
                       "Send X-Frame-Options: DENY or CSP frame-ancestors 'none'.", rule="security.header")
        if target.scheme == "https" and "strict-transport-security" not in headers:
            result.add(Severity.MEDIUM, "Strict-Transport-Security header is missing",
                       "Browsers are not told to always use HTTPS, allowing downgrade attacks.",
                       "Send Strict-Transport-Security: max-age=31536000; includeSubDomains.", rule="security.header")
        for name in ("server", "x-powered-by", "x-aspnet-version", "x-aspnetmvc-version"):
            if name in headers and (name != "server" or re.search(r"\d", headers[name])):
                result.add(Severity.LOW, f"{name.title()} header discloses technology details",
                           "Version banners help attackers pick matching exploits.",
                           "Remove or genericise the header.", evidence=f"{name}: {headers[name]}", rule="security.banner")
        result.test("HTTP security headers (live)", Status.PASSED if len(result.findings) == before else Status.WARNING,
                    f"{len(result.findings) - before} header issue(s) on {target.base}/")

        if target.scheme == "http" and not target.is_local:
            result.add(Severity.HIGH, "Application is served over plain HTTP",
                       "All traffic, including credentials and tokens, is readable on the network.",
                       "Serve the application over HTTPS only and redirect HTTP to HTTPS.", rule="security.transport")
            result.test("Encrypted transport (live)", False, "Target uses http:// on a non-local host")
        elif target.scheme == "https":
            result.test("Encrypted transport (live)", True, "Target uses HTTPS")

        for cookie_header in resp.headers.get_list("set-cookie"):
            name = cookie_header.split("=", 1)[0]
            lower = cookie_header.lower()
            missing = [flag for flag, token in (("HttpOnly", "httponly"), ("SameSite", "samesite")) if token not in lower]
            if target.scheme == "https" and "secure" not in lower:
                missing.append("Secure")
            if missing:
                result.add(Severity.MEDIUM, f"Cookie '{name}' is missing {', '.join(missing)}",
                           "Without these flags the cookie can be stolen by scripts, sent cross-site or over HTTP.",
                           "Set HttpOnly, Secure and SameSite on every session cookie.", rule="security.cookie")

        probe_origin = "https://cooper-qa-origin-probe.invalid"
        cors = target.request("GET", "/", headers={"Origin": probe_origin})
        if cors is not None:
            allow = cors.headers.get("access-control-allow-origin", "")
            creds = cors.headers.get("access-control-allow-credentials", "").lower() == "true"
            if allow == probe_origin:
                result.add(Severity.HIGH if creds else Severity.MEDIUM,
                           "CORS reflects arbitrary origins" + (" with credentials" if creds else ""),
                           "The server echoed an unknown Origin back in Access-Control-Allow-Origin" +
                           (", and allows credentials - any website can act as a logged-in user." if creds else "."),
                           "Validate the Origin against an explicit allow-list.",
                           evidence=f"Origin: {probe_origin} -> Access-Control-Allow-Origin: {allow}", rule="security.cors-live")
                result.test("CORS behaviour (live)", False, "Arbitrary origin is reflected")
            elif allow == "*":
                result.add(Severity.LOW, "CORS allows every origin (live)",
                           "Responses are readable from any website. Acceptable only for fully public, unauthenticated APIs.",
                           "Restrict Access-Control-Allow-Origin to known front-ends.", rule="security.cors-live")
                result.test("CORS behaviour (live)", Status.WARNING, "Access-Control-Allow-Origin: *")
            else:
                result.test("CORS behaviour (live)", True, "Unknown origins are not allowed")
