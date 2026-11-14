"""H. Authentication and Authorization Tester."""
from __future__ import annotations

import base64
import json
import time
import uuid

from adapters.base_adapter import sample_path
from core.models import EngineResult, Severity, Status
from engines.base_engine import BaseEngine, EngineContext
from engines.common import CODE, CS, JAVA, JS, PHP, PY, Rule, Target, all_endpoints, get_auth, get_target, run_rules, try_login

STATIC_RULES = [
    Rule("auth.jwt-none", r"alg(?:orithm)?s?[\"']?\s*[:=]\s*\[?\s*[\"']none[\"']|verify_signature[\"']?\s*:\s*False|"
         r"jwt\.decode\([^)\n]*verify\s*=\s*False|\.decode\([^)\n]*options\s*=\s*\{[^}]*verify_signature[^}]*False|"
         r"ignoreExpiration\s*:\s*true|\.setAllowedClockSkewSeconds\(\s*\d{5,}|jwt\.decode\(\s*\w+\s*\)(?!\s*\.)",
         Severity.CRITICAL, "JWT signature or expiry verification is disabled",
         "Tokens are accepted without verifying who issued them, so anyone can forge an identity.",
         "Always verify the signature with a fixed algorithm list and enforce expiry.", CODE),
    Rule("auth.jwt-weak-secret", r"(?:jwt|token)[_\-]?(?:secret|key)\w*[\"']?\s*[:=]\s*[\"'](secret|changeme|password|"
         r"123456|test|jwt_?secret|my_?secret|supersecret|key|[a-z0-9]{1,10})[\"']", Severity.HIGH, "Weak or default JWT secret",
         "Short or well-known signing secrets can be brute-forced, allowing token forgery.",
         "Use a random secret of at least 256 bits from environment configuration, or asymmetric keys.", None),
    Rule("auth.password-weak-hash", r"(?:md5|sha1|sha256|sha512)\s*\(\s*[^)\n]*passw|"
         r"hashlib\.(?:md5|sha1|sha256|sha512)\([^)\n]*passw|MessageDigest[^\n;]*\n?[^\n;]*passw|"
         r"createHash\([^)]*\)[^\n;]*passw|passw\w*[^\n;]*createHash\(", Severity.HIGH, "Password hashed with a fast hash",
         "MD5/SHA hashes are fast to brute-force, even when salted.",
         "Use bcrypt, scrypt, Argon2 or PBKDF2 with a per-user salt.", CODE),
    Rule("auth.password-plain", r"(?:user|account|row|record|result)\w*(?:\.|->|\[[\"'])password[\"'\]]*\s*(?:===?|!==?)\s*"
         r"(?:\w+\.)*(?:password|pwd|pass)\b|(?:password|pwd)\s*(?:===?|!==?)\s*(?:user|account|row)\w*(?:\.|->)password",
         Severity.CRITICAL, "Password compared in plain text",
         "The stored password is compared directly with the submitted one, which means passwords are stored unhashed.",
         "Store only a slow salted hash and verify with the hashing library's compare function.", CODE),
    Rule("auth.session-insecure", r"SESSION_COOKIE_SECURE\s*=\s*False|SESSION_COOKIE_HTTPONLY\s*=\s*False|"
         r"httpOnly\s*:\s*false|setHttpOnly\(\s*false\s*\)|HttpOnly\s*=\s*false|'http_only'\s*=>\s*false|"
         r"'secure'\s*=>\s*false", Severity.MEDIUM, "Session cookie flags are weakened",
         "Without HttpOnly/Secure the session cookie can be stolen by scripts or read over plain HTTP.",
         "Enable HttpOnly, Secure and SameSite on session cookies.", None),
    Rule("auth.session-long", r"(?:maxAge|expires|SESSION_COOKIE_AGE|lifetime|expiresIn)[\"']?\s*[:=]\s*[\"']?"
         r"(?:\d{9,}|[3-9]\d\s*\*\s*24\s*\*\s*60|365d|[1-9]\d{2,}d|\d+y)", Severity.LOW, "Very long session or token lifetime",
         "Long-lived sessions extend the window in which a stolen session can be used.",
         "Shorten the lifetime and refresh sessions on activity.", None),
    Rule("auth.hardcoded-login", r"(?:username|user|email)\s*===?\s*[\"']\w+[\"']\s*&&\s*(?:password|pwd)\s*===?\s*[\"'][^\"']+[\"']",
         Severity.CRITICAL, "Hard-coded login credentials", "A fixed username/password pair grants access to anyone who reads the code.",
         "Remove the backdoor and authenticate against the user store.", CODE),
    Rule("auth.permit-all", r"\.anyRequest\(\)\s*\.permitAll\(\)|permission_classes\s*=\s*\[\s*AllowAny\s*\]|"
         r"@PermitAll|\[AllowAnonymous\]\s*\n\s*(?:\[[^\]]+\]\s*\n\s*)*public\s+class", Severity.MEDIUM,
         "Access control is opened to everyone", "The rule allows unauthenticated access to everything in its scope.",
         "Require authentication by default and open only the routes that must be public.", JAVA + PY + CS),
]


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def decode_jwt(token: str):
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        pad = lambda s: s + "=" * (-len(s) % 4)  # noqa: E731
        return (json.loads(base64.urlsafe_b64decode(pad(parts[0]))), json.loads(base64.urlsafe_b64decode(pad(parts[1]))))
    except (ValueError, TypeError):
        return None


class AuthenticationEngine(BaseEngine):
    id = "authentication"
    name = "Authentication & Authorization Tester"
    category = "Authentication"
    description = "Login mechanisms, JWT handling, sessions, password security, role checks and broken access control."

    def run(self, ctx: EngineContext, result: EngineResult) -> None:
        ctx.log("Static analysis of authentication code...")
        before = len(result.findings)
        run_rules(ctx, result, STATIC_RULES)
        result.findings += ctx.adapter_findings("auth")
        found = result.findings[before:]
        serious = any(f.severity in (Severity.CRITICAL, Severity.HIGH) for f in found)
        result.test("Authentication code review", Status.FAILED if serious else Status.WARNING if found else Status.PASSED,
                    f"{len(found)} finding(s) in authentication-related code")
        self._coverage(ctx, result)
        self._rbac(ctx, result)
        ctx.progress(40)

        state, target = get_target(ctx)
        if state != "ok":
            for label in ("Unauthenticated access to protected endpoints", "Login mechanism", "Token validation"):
                result.test(label, Status.NOT_TESTED, "No reachable target URL")
            result.limit("Live authentication checks were not run because no reachable target URL was provided.")
            return
        self._unauthenticated(ctx, result, target)
        ctx.progress(60)
        self._login(ctx, result, target)
        ctx.progress(80)
        self._tokens(ctx, result, target)
        result.metrics["HTTP requests sent"] = target.requests
        result.limit("Horizontal access control (one user reading another user's records) needs two accounts and "
                     "knowledge of the data model, and was not tested.")

    # ------------------------------------------------------------------ static
    def _coverage(self, ctx: EngineContext, result: EngineResult) -> None:
        endpoints = ctx.endpoints
        known = [e for e in endpoints if e.protected is not None]
        if not known:
            result.test("Endpoint protection coverage", Status.NOT_TESTED, "Protection could not be determined from code")
            return
        open_eps = [e for e in known if not e.protected]
        writes_open = [e for e in open_eps if e.method in ("POST", "PUT", "PATCH", "DELETE")
                       and not any(k in e.path.lower() for k in ("login", "register", "signup", "sign-up", "signin", "token",
                                                                   "auth", "password", "webhook", "refresh", "callback", "health"))]
        result.metrics["Endpoints with an auth guard"] = len(known) - len(open_eps)
        result.metrics["Endpoints without an auth guard"] = len(open_eps)
        if writes_open:
            result.add(Severity.HIGH if len(writes_open) > 2 else Severity.MEDIUM,
                       f"{len(writes_open)} state-changing endpoint(s) have no visible authentication",
                       "No guard, decorator or middleware protecting these write endpoints was found near their declaration.",
                       "Require authentication on every endpoint that creates, changes or deletes data. If protection is "
                       "applied globally elsewhere, confirm it with a live test.",
                       writes_open[0].file, writes_open[0].line,
                       ", ".join(f"{e.method} {e.path}" for e in writes_open[:12]), "auth.unprotected")
        result.test("Endpoint protection coverage", Status.WARNING if writes_open else Status.PASSED,
                    f"{len(known) - len(open_eps)} of {len(known)} endpoints show an authentication guard")

    def _rbac(self, ctx: EngineContext, result: EngineResult) -> None:
        sources = ctx.adapter.source_files(ctx.fs)
        has_roles = ctx.fs.contains(
            r"@PreAuthorize|@Secured|@RolesAllowed|hasRole|hasAuthority|\[Authorize\([^)]*(Roles|Policy)|@Roles\(|RolesGuard|"
            r"permission_required|has_perm|IsAdminUser|permission_classes|user_passes_test|->can\(|Gate::|middleware\([^)]*(role|can:|permission)|"
            r"\bis_?admin\b|\.role\s*[!=]==?|requireRole|checkRole|authorize\(|casl|accesscontrol|scopes\s*=", files=sources)
        result.test("Role-based access control present", Status.PASSED if has_roles else Status.WARNING,
                    "Role or permission checks were found" if has_roles else "No role or permission checks were found")
        if not has_roles and len(ctx.endpoints) > 5:
            result.add(Severity.LOW, "No role or permission checks found",
                       "Every authenticated user appears to have the same rights.",
                       "If the application has administrative functions, restrict them by role or permission.",
                       rule="auth.rbac")

    # ------------------------------------------------------------------ live
    def _unauthenticated(self, ctx: EngineContext, result: EngineResult, target: Target) -> None:
        protected = [e for e in all_endpoints(ctx) if e.protected and e.method == "GET"][:30]
        if not protected:
            result.test("Unauthenticated access to protected endpoints", Status.NOT_TESTED,
                        "No GET endpoint is marked as protected in code or documentation")
            return
        exposed = []
        for e in protected:
            ctx.check()
            resp = target.request("GET", sample_path(e.path))
            if resp is not None and 200 <= resp.status_code < 300 and len(resp.content) > 2:
                exposed.append((e, resp.status_code))
        for e, code in exposed[:10]:
            result.add(Severity.HIGH, f"Protected endpoint answers without credentials: GET {e.path}",
                       f"The endpoint is marked as protected but returned HTTP {code} to an anonymous request.",
                       "Verify the guard is actually applied to this route (ordering of middleware, missing decorator).",
                       e.file, e.line, f"GET {e.path} (no credentials) -> {code}", "auth.broken-access")
        result.test("Unauthenticated access to protected endpoints", not exposed,
                    f"{len(protected)} protected endpoint(s) requested anonymously, {len(exposed)} returned data")

        bogus = {"Authorization": "Bearer cooper.qa.invalid-token"}
        accepted = 0
        for e in protected[:10]:
            anon = target.request("GET", sample_path(e.path))
            resp = target.request("GET", sample_path(e.path), headers=bogus)
            if anon is not None and resp is not None and anon.status_code in (401, 403) and 200 <= resp.status_code < 300:
                accepted += 1
                result.add(Severity.CRITICAL, f"Invalid token is accepted on GET {e.path}",
                           "A syntactically invalid bearer token was enough to pass authentication.",
                           "Verify token signatures; reject anything that fails validation.", e.file, e.line,
                           rule="auth.token-bypass")
        result.test("Invalid tokens are rejected", accepted == 0, f"{accepted} endpoint(s) accepted a garbage token")

    def _login(self, ctx: EngineContext, result: EngineResult, target: Target) -> None:
        cfg = ctx.config
        if not cfg.auth_login_path:
            result.test("Login mechanism", Status.NOT_TESTED, "No login path was supplied")
            result.limit("Login behaviour (wrong passwords, lockout, enumeration) was not tested because no login "
                         "path was supplied.")
            return
        if target.scheme == "http" and not target.is_local:
            result.add(Severity.HIGH, "Credentials are submitted over plain HTTP",
                       "Usernames and passwords travel unencrypted to this login endpoint.",
                       "Serve the login endpoint over HTTPS only.", rule="auth.transport")
        ghost = f"cooperqa-{uuid.uuid4().hex[:10]}@example.invalid"
        resp, mode = try_login(target, cfg.auth_login_path, ghost, "Wrong-Password-" + uuid.uuid4().hex[:8])
        if resp is None:
            result.test("Login mechanism", Status.INCONCLUSIVE, "The login endpoint did not respond")
            return
        if resp.status_code == 404:
            result.test("Login mechanism", Status.INCONCLUSIVE, f"{cfg.auth_login_path} returned 404")
            return
        if mode:
            result.add(Severity.CRITICAL, "Login accepts unknown credentials",
                       "A random, non-existent account with a random password was accepted.",
                       "Fix credential verification immediately.", evidence=f"POST {cfg.auth_login_path} -> {resp.status_code}",
                       rule="auth.login")
        result.test("Login rejects invalid credentials", not mode, f"Unknown account -> HTTP {resp.status_code}")

        if cfg.auth_username and cfg.auth_password:
            auth = get_auth(ctx)
            ok = bool(auth.token or auth.cookies)
            result.test("Login accepts valid credentials", ok,
                        "Signed in with the supplied account" if ok else "The supplied credentials were rejected")
            wrong, wrong_mode = try_login(target, cfg.auth_login_path, cfg.auth_username, "Wrong-" + uuid.uuid4().hex[:10])
            if wrong is not None:
                if wrong_mode:
                    result.add(Severity.CRITICAL, "Login succeeds with a wrong password",
                               "The real account was accepted with a random password.", "Fix password verification immediately.",
                               rule="auth.login")
                result.test("Login rejects a wrong password", not wrong_mode, f"HTTP {wrong.status_code}")
                same = wrong.status_code == resp.status_code and wrong.content == resp.content
                if not same and not wrong_mode:
                    result.add(Severity.LOW, "Login response reveals whether an account exists",
                               "An unknown account and a known account with a wrong password get different responses, "
                               "which lets attackers enumerate valid usernames.",
                               "Return the same status and message for every failed login.",
                               evidence=f"unknown user -> {resp.status_code}/{len(resp.content)}B, wrong password -> "
                                        f"{wrong.status_code}/{len(wrong.content)}B", rule="auth.enumeration")
                result.test("Login does not reveal valid usernames", Status.PASSED if same else Status.WARNING, "")
            if auth.response is not None:
                for cookie in auth.response.headers.get_list("set-cookie"):
                    lower = cookie.lower()
                    missing = [n for n, t in (("HttpOnly", "httponly"), ("SameSite", "samesite")) if t not in lower]
                    if target.scheme == "https" and "secure" not in lower:
                        missing.append("Secure")
                    if missing:
                        result.add(Severity.MEDIUM, f"Session cookie '{cookie.split('=', 1)[0]}' is missing {', '.join(missing)}",
                                   "The session cookie can be stolen by scripts, sent cross-site or over HTTP.",
                                   "Set HttpOnly, Secure and SameSite on the session cookie.", rule="auth.cookie-flags")
        # Brute-force protection: repeated failures for an account that does not exist (no real account is locked).
        limited = False
        for _ in range(8):
            ctx.check()
            r, _m = try_login(target, cfg.auth_login_path, ghost, "x" + uuid.uuid4().hex[:8])
            if r is not None and r.status_code in (429, 423):
                limited = True
                break
        if not limited:
            result.add(Severity.MEDIUM, "No brute-force protection on login",
                       "Repeated failed logins were never throttled or blocked (no HTTP 429/423).",
                       "Rate-limit login attempts per account and per IP, and add progressive delays or lockout.",
                       rule="auth.rate-limit")
        result.test("Login attempts are rate-limited", Status.PASSED if limited else Status.WARNING,
                    "Throttling observed" if limited else "8 rapid failures were all processed")

    def _tokens(self, ctx: EngineContext, result: EngineResult, target: Target) -> None:
        auth = get_auth(ctx)
        if not auth.token:
            result.test("Token validation", Status.NOT_TESTED, "No bearer token is available (supply credentials or a token)")
            return
        decoded = decode_jwt(auth.token)
        if not decoded:
            result.test("Token validation", Status.NOT_TESTED, "The token is opaque (not a JWT), so its contents cannot be inspected")
            return
        header, claims = decoded
        result.metrics["JWT algorithm"] = header.get("alg", "?")
        if str(header.get("alg", "")).lower() == "none":
            result.add(Severity.CRITICAL, "Server issues unsigned tokens (alg=none)", "The token carries no signature.",
                       "Sign tokens with HS256/RS256/ES256.", rule="auth.jwt")
        if "exp" not in claims:
            result.add(Severity.MEDIUM, "JWT has no expiry", "The token never expires, so a leaked token is valid forever.",
                       "Add an exp claim with a short lifetime.", rule="auth.jwt")
        else:
            try:
                hours = (float(claims["exp"]) - float(claims.get("iat", time.time()))) / 3600
                result.metrics["JWT lifetime (hours)"] = round(hours, 1)
                if hours > 24:
                    result.add(Severity.LOW, "JWT lifetime is longer than 24 hours",
                               f"The access token is valid for about {hours:.0f} hours.",
                               "Use short-lived access tokens with refresh tokens.", rule="auth.jwt")
            except (TypeError, ValueError):
                pass
        leaked = [k for k in claims if any(s in k.lower() for s in ("password", "pwd", "secret", "ssn", "card"))]
        if leaked:
            result.add(Severity.HIGH, "JWT payload contains sensitive fields",
                       f"The token payload is only encoded, not encrypted, and includes: {', '.join(leaked)}.",
                       "Keep only identifiers and roles in the token.", rule="auth.jwt")
        probe = next((e for e in all_endpoints(ctx) if e.protected and e.method == "GET"), None)
        if not probe:
            result.test("Token validation", Status.NOT_TESTED, "No protected GET endpoint is known to test tokens against")
            return
        path = sample_path(probe.path)
        good = target.request("GET", path, headers=auth.headers)
        if good is None or good.status_code in (401, 403):
            result.test("Token validation", Status.INCONCLUSIVE, f"The valid token was not accepted on {probe.path}")
            return
        head, payload, signature = auth.token.split(".")
        forged_none = f"{_b64(json.dumps({**header, 'alg': 'none'}).encode())}.{payload}."
        tampered = f"{head}.{payload}.{signature[:-2]}{'AA' if not signature.endswith('AA') else 'BB'}"
        outcomes = []
        for label, token, title in (("alg=none", forged_none, "Unsigned tokens (alg=none) are accepted"),
                                    ("tampered signature", tampered, "Tokens with an invalid signature are accepted")):
            resp = target.request("GET", path, headers={"Authorization": f"Bearer {token}"})
            rejected = resp is None or resp.status_code in (400, 401, 403)
            outcomes.append(rejected)
            if not rejected:
                result.add(Severity.CRITICAL, title,
                           f"A forged token ({label}) was accepted on GET {probe.path}: anyone can impersonate any user.",
                           "Verify signatures with a pinned algorithm list on every request.",
                           probe.file, probe.line, f"GET {probe.path} with {label} -> {resp.status_code}", "auth.jwt")
        result.test("Token validation", all(outcomes), "Forged tokens rejected" if all(outcomes) else "A forged token was accepted")
