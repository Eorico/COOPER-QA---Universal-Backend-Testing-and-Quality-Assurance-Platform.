"""Intelligent error diagnosis: why did a check or request fail, and what to look at next.

Works from structured context when an engine provides it (endpoint, assertion, expected/actual, status code,
response body) and falls back to reading the check's detail text. Pure heuristics, no network, no storage.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

STATUS_CAUSES: dict[int, tuple[str, list[str], list[str]]] = {
    400: ("Bad request", ["The request body or parameters do not match what the endpoint expects.",
                          "A required field is missing, has the wrong type, or the JSON is malformed."],
          ["Compare the payload with the endpoint's schema (OpenAPI) or DTO.", "Read the error message in the response body."]),
    401: ("Not authenticated", ["No credentials were sent, or the token/session is missing, expired or invalid.",
                                "The login step before this request failed, so no token was available."],
          ["Check the Authorization header and that the token is still valid.", "Run the login request first and extract the token."]),
    403: ("Forbidden", ["The caller is authenticated but lacks the role or permission for this action.",
                        "CSRF protection or an IP/origin restriction rejected the request."],
          ["Use an account with the required role, or confirm the restriction is intended.",
           "For cookie sessions, send the CSRF token the framework expects."]),
    404: ("Not found", ["The route does not exist at this path (prefix, version or trailing slash differs).",
                        "The record id does not exist, was deleted, or belongs to another user.",
                        "The application hides unauthorized records behind 404 on purpose."],
          ["Check the base URL and route prefix against the code or OpenAPI description.",
           "Confirm the id was created earlier in the workflow."]),
    405: ("Method not allowed", ["The path exists but does not accept this HTTP method."],
          ["Check which methods the route declares (GET/POST/PUT/PATCH/DELETE)."]),
    409: ("Conflict", ["A unique constraint was violated (duplicate e-mail, username or key).",
                       "The record changed since it was read (optimistic locking)."],
          ["Use unique test values per run.", "Re-read the record before updating it."]),
    413: ("Payload too large", ["The body exceeds the server's size limit."], ["Send a smaller body or raise the limit deliberately."]),
    415: ("Unsupported media type", ["The Content-Type header does not match what the endpoint parses."],
          ["Send JSON with Content-Type: application/json, or use the form encoding the endpoint expects."]),
    422: ("Validation failed", ["The body is well-formed but values break validation rules (required, format, range)."],
          ["Read the validation errors in the response body and fix the listed fields."]),
    429: ("Rate limited", ["Too many requests in a short time; the API is throttling the client."],
          ["Slow down, or raise the limit for the test environment."]),
    500: ("Server error", ["An unhandled exception in the handler (null value, failed query, bad cast).",
                           "A dependency such as the database or cache is unavailable.",
                           "Input that should have been rejected with 4xx reached code that could not handle it."],
          ["Check the server log for the stack trace at the time of the request.",
           "Add validation so bad input is rejected with 400/422 instead of crashing."]),
    502: ("Bad gateway", ["A proxy or gateway could not get a valid answer from the application."],
          ["Check that the application process is running behind the proxy."]),
    503: ("Service unavailable", ["The application is starting, overloaded or in maintenance mode."],
          ["Retry after the service is healthy; check health endpoints and resource limits."]),
    504: ("Gateway timeout", ["The application took too long to answer behind a proxy."],
          ["Look for slow queries or blocking calls in this endpoint."]),
}

TEXT_HINTS: list[tuple[str, str, list[str], list[str]]] = [
    (r"IDOR|other users'? records|another user", "Broken object-level authorization",
     ["The endpoint loads the record by id without checking that it belongs to the caller.",
      "Ownership or tenant filters are applied on lists but not on single-record reads, updates or deletes."],
     ["Check record ownership (or tenant) on every read, update and delete.",
      "Return 404 or 403 for records the caller does not own."]),
    (r"low-privilege|role restriction|administrative endpoint|role", "Missing role check",
     ["The route requires a signed-in user but not a specific role or permission.",
      "The role guard is declared but not applied to this route (ordering, missing decorator)."],
     ["Add a role/permission guard (for example admin only) to administrative routes.",
      "Test the route with a low-privilege account after the fix."]),
    (r"expired token", "Token expiry not enforced",
     ["The exp claim is not validated, or the clock skew allowance is very large."],
     ["Validate exp on every request with a small clock skew."]),
    (r"server error|crash", "Server error", STATUS_CAUSES[500][1], STATUS_CAUSES[500][2]),
    (r"connect(ion)?\s*(refused|error)|ConnectError|actively refused|No response",
     "No connection", ["The application is not running, or listens on a different host or port.",
                       "A firewall or proxy blocks the connection."],
     ["Start the application and confirm the base URL (scheme, host and port)."]),
    (r"timed?\s*out|Timeout", "Timed out", ["The endpoint is slow (heavy query, external call) or hung.",
                                            "The request timeout is shorter than the endpoint needs."],
     ["Profile the endpoint; check database indexes and external calls.", "Raise the timeout only if the slowness is expected."]),
    (r"certificate|SSL|TLS", "TLS problem", ["The certificate is self-signed, expired or for another host name."],
     ["Use a valid certificate, or turn off TLS verification for a local test environment only."]),
    (r"not valid JSON|is not JSON|JSONDecodeError", "Unexpected response format",
     ["The endpoint returned HTML or text (an error page or a login redirect) instead of JSON."],
     ["Check the response body; a framework error page usually names the exception."]),
    (r"Unknown variable", "Missing variable", ["The request uses a {{variable}} that has no value yet."],
     ["Define it under Variables, or extract it from an earlier response."]),
    (r"No module|ModuleNotFound|Cannot find module|package .* not found|could not resolve",
     "Missing dependency", ["A package the test imports is not declared in the project's dependency file."],
     ["Add the package to requirements.txt / package.json / pom.xml / *.csproj / composer.json."]),
    (r"assert|expected .* (but|got)|AssertionError", "Assertion failed",
     ["The code returned a different value from the one the test expects."],
     ["Compare expected and actual values; check recent changes to the code under test."]),
    (r"401|unauthori[sz]ed", "Not authenticated", STATUS_CAUSES[401][1], STATUS_CAUSES[401][2]),
    (r"403|forbidden", "Forbidden", STATUS_CAUSES[403][1], STATUS_CAUSES[403][2]),
]


@dataclass
class Diagnosis:
    title: str
    endpoint: str = ""
    failed_assertion: str = ""
    expected: str = ""
    actual: str = ""
    status_code: Optional[int] = None
    causes: list[str] = field(default_factory=list)
    next_steps: list[str] = field(default_factory=list)
    evidence: str = ""

    @property
    def summary(self) -> str:
        bits = [self.title]
        if self.endpoint:
            bits.append(self.endpoint)
        if self.failed_assertion:
            bits.append(f"failed: {self.failed_assertion}")
        return " · ".join(bits)


def _status_from(text: str) -> Optional[int]:
    m = re.search(r"(?:HTTP|->|status(?: code)?|returned)\s*:?\s*([1-5]\d\d)\b", text or "", re.I)
    return int(m.group(1)) if m else None


def diagnose(name: str = "", detail: str = "", context: Optional[dict] = None) -> Diagnosis:
    """Explain a failed check. ``context`` may hold endpoint, assertion, expected, actual, status_code, body."""
    ctx = dict(context or {})
    code = ctx.get("status_code")
    if code is None:
        code = _status_from(" ".join([str(ctx.get("actual", "")), detail]))
    text = " ".join([name, detail, str(ctx.get("actual", "")), str(ctx.get("body", ""))[:2000]])
    d = Diagnosis(title="Check failed", endpoint=str(ctx.get("endpoint", "")), failed_assertion=str(ctx.get("assertion", "")),
                  expected=str(ctx.get("expected", "")), actual=str(ctx.get("actual", "")), status_code=code)
    if code in STATUS_CAUSES:
        d.title, d.causes, d.next_steps = STATUS_CAUSES[code][0], list(STATUS_CAUSES[code][1]), list(STATUS_CAUSES[code][2])
    elif code and 500 <= code < 600:
        d.title, d.causes, d.next_steps = STATUS_CAUSES[500][0], list(STATUS_CAUSES[500][1]), list(STATUS_CAUSES[500][2])
    for rx, title, causes, steps in TEXT_HINTS:
        if re.search(rx, text, re.I):
            if not d.causes or title in ("Broken object-level authorization", "Missing role check",
                                          "Token expiry not enforced"):
                d.title = title
                if d.causes and title != "Server error":
                    d.causes, d.next_steps = [], []
            d.causes += [c for c in causes if c not in d.causes]
            d.next_steps += [s for s in steps if s not in d.next_steps]
            break
    access = re.search(r"IDOR|other users|another user|role|privilege|administrative|expired token", text, re.I)
    if code and 200 <= code < 300 and d.expected and d.expected.startswith(("4", "40", "42")) and not access:
        d.title = "Request accepted that should have been rejected"
        d.causes = ["Input validation is missing or too lenient for this field.",
                    "The endpoint ignores unknown or invalid values instead of rejecting them."]
        d.next_steps = ["Add server-side validation (required fields, types, lengths, formats).",
                        "Return 400 or 422 with a clear error message for invalid input."]
    body = str(ctx.get("body", ""))
    m = re.search(r"(Traceback \(most recent call last\)[\s\S]{0,400}|\w+(Exception|Error)\b[^\n]{0,160})", body)
    if m:
        d.evidence = m.group(0)[:400]
        d.causes.insert(0, "The response contains an exception message: the server crashed while handling the request.")
    elif body:
        d.evidence = body[:300]
    if not d.causes:
        d.causes = ["The observed result differs from what the check expects; see the detail text."]
        d.next_steps = ["Reproduce the request in the API Client and inspect the full response."]
    return d


def as_html(d: Diagnosis, muted: str = "#5c574b", accent: str = "#9a6f00") -> str:
    from html import escape
    rows = []
    if d.endpoint:
        rows.append(f"<p><b>Affected endpoint</b><br><span style='font-family:Consolas,monospace;'>{escape(d.endpoint)}</span></p>")
    if d.failed_assertion or d.expected or d.actual:
        rows.append("<p><b>Failed assertion</b><br>" + escape(d.failed_assertion or "-")
                    + (f"<br><span style='color:{muted};'>expected</span> {escape(d.expected)}" if d.expected else "")
                    + (f"<br><span style='color:{muted};'>actual</span> {escape(d.actual)}" if d.actual else "") + "</p>")
    rows.append(f"<p style='font-weight:bold; color:{accent}; margin-bottom:2px;'>POSSIBLE CAUSES</p><ul>"
                + "".join(f"<li>{escape(c)}</li>" for c in d.causes) + "</ul>")
    rows.append(f"<p style='font-weight:bold; color:{accent}; margin-bottom:2px;'>WHAT TO CHECK NEXT</p><ul>"
                + "".join(f"<li>{escape(s)}</li>" for s in d.next_steps) + "</ul>")
    if d.evidence:
        rows.append(f"<p><b>Evidence</b><br><span style='font-family:Consolas,monospace;'>{escape(d.evidence)}</span></p>")
    return f"<h3 style='margin-bottom:4px;'>Diagnosis: {escape(d.title)}</h3>" + "".join(rows)
