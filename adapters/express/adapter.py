from __future__ import annotations

import re

from adapters.base_adapter import BaseAdapter, finding, join_path, line_of
from adapters.manifests import has_dep, node_deps, read_package_json
from core.models import Endpoint, Severity, TestPlan

JS_EXTS = (".js", ".mjs", ".cjs", ".ts")
_ROUTE = re.compile(r"\b(\w+)\.(get|post|put|delete|patch)\(\s*(['\"`])(/[^'\"`]*)\3([^\n]*)")
_MOUNT = re.compile(r"\.use\(\s*['\"`](/[^'\"`]*)['\"`]\s*,\s*(?:[\w.]+\s*,\s*)*(?:require\(\s*['\"`]([^'\"`]+)['\"`]\s*\)|(\w+))")
_IMPORT = re.compile(r"(?:const|let|var)\s+(\w+)\s*=\s*require\(\s*['\"`]([^'\"`]+)['\"`]\s*\)|"
                     r"import\s+(\w+)\s+from\s+['\"`]([^'\"`]+)['\"`]")
_AUTH = r"auth|verifytoken|verifyjwt|isauthenticated|passport|protect|ensurelogged|requirelogin|checkjwt|guard|isadmin|requirerole"
_HTTP_CLIENTS = {"axios", "http", "https", "request", "fetch", "client", "api", "superagent", "got", "$", "agent"}


def node_test_plan(fs) -> TestPlan:
    pkg = read_package_json(fs)
    deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
    install = "(npm ci --no-audit --no-fund || npm install --no-audit --no-fund)"
    plan = TestPlan(image="node:20-slim", install_cmd=install, test_cmd="npm test --silent",
                    env={"CI": "true", "NODE_ENV": "test", "npm_config_cache": "/deps",
                         "npm_config_update_notifier": "false"})
    if "jest" in deps or "ts-jest" in deps:
        plan.test_cmd = ("npx jest --ci --json --outputFile=/out/jest.json --coverage "
                         "--coverageReporters=cobertura --coverageDirectory=/out")
    elif "vitest" in deps:
        plan.test_cmd = "npx vitest run --reporter=junit --outputFile=/out/junit.xml"
    elif "mocha" in deps:
        plan.test_cmd = "npx mocha --exit --reporter xunit --reporter-option output=/out/junit.xml"
    elif not (pkg.get("scripts") or {}).get("test"):
        plan.notes.append("package.json has no test script and no known test runner dependency.")
    return plan


class ExpressAdapter(BaseAdapter):
    id = "express"
    name = "Express.js"
    language = "JavaScript"
    source_exts = (".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx")
    test_path_pattern = r"(^|/)(tests?|__tests__|spec|e2e)/|\.(test|spec|e2e-spec)\.[cm]?[jt]sx?$"

    def detect(self, fs):
        deps = node_deps(fs)
        if has_dep(deps, "@nestjs/core"):
            return 0.3
        if has_dep(deps, "express"):
            return 0.9
        if fs.contains(r"require\(['\"]express['\"]\)|from ['\"]express['\"]", exts=JS_EXTS):
            return 0.8
        return 0.0

    def detect_language(self, fs):
        return "TypeScript" if len(fs.with_ext(".ts")) > len(fs.with_ext(".js", ".mjs", ".cjs")) else "JavaScript"

    def dependencies(self, fs):
        return node_deps(fs)

    def discover_endpoints(self, fs):
        files = [f for f in self.source_files(fs) if not f.endswith((".jsx", ".tsx"))]
        mounts: dict[str, str] = {}  # last path segment of a router module -> mount prefix
        for rel in files:
            text = fs.text(rel)
            if ".use(" not in text:
                continue
            imports = {}
            for m in _IMPORT.finditer(text):
                imports[m.group(1) or m.group(3)] = m.group(2) or m.group(4)
            for m in _MOUNT.finditer(text):
                module = m.group(2) or imports.get(m.group(3) or "", "")
                if module.startswith("."):
                    key = re.sub(r"\.[cm]?[jt]s$", "", module.rstrip("/").rsplit("/", 1)[-1])
                    mounts[key] = m.group(1)
        endpoints = []
        for rel in files:
            text = fs.text(rel)
            stem = re.sub(r"\.[cm]?[jt]s$", "", rel.rsplit("/", 1)[-1])
            key = rel.split("/")[-2] if stem == "index" and "/" in rel else stem
            prefix = mounts.get(key, "")
            file_guard = bool(re.search(r"\b\w+\.use\(\s*(?!['\"`])[^)]*(" + _AUTH + ")", text, re.I))
            for m in _ROUTE.finditer(text):
                if m.group(1) in _HTTP_CLIENTS:
                    continue
                handlers = re.split(r"=>|function|async", m.group(5), maxsplit=1)[0]
                protected = file_guard or bool(re.search(_AUTH, handlers, re.I))
                endpoints.append(Endpoint(m.group(2).upper(), join_path(prefix, m.group(4)), rel,
                                          line_of(text, m.start()), protected))
        return endpoints

    def test_plan(self, fs):
        return node_test_plan(fs)

    def validate(self, fs):
        out = []
        deps = self.dependencies(fs)
        src = self.source_files(fs)
        if not has_dep(deps, "helmet"):
            out.append(finding("security.headers", Severity.MEDIUM, "helmet is not installed",
                               "Express sets no security headers by default (CSP, HSTS, X-Content-Type-Options, frame options).",
                               "Install helmet and register app.use(helmet()) before the routes."))
        if not has_dep(deps, "express-rate-limit", "rate-limiter-flexible", "express-slow-down", "express-brute"):
            out.append(finding("security.rate-limit", Severity.LOW, "No rate-limiting package found",
                               "Login and other expensive endpoints can be hammered without restriction.",
                               "Add express-rate-limit to authentication and public write endpoints."))
        if not has_dep(deps, "joi", "zod", "express-validator", "yup", "ajv", "celebrate", "class-validator", "superstruct"):
            out.append(finding("security.validation", Severity.LOW, "No request validation library found",
                               "Request bodies appear to be used without schema validation.",
                               "Validate input with zod, joi or express-validator before it reaches handlers."))
        for rel, line, text in fs.grep(r"\.use\(\s*cors\(\s*\)\s*\)|origin\s*:\s*(['\"]\*['\"]|true)", files=src):
            out.append(finding("security.cors", Severity.MEDIUM, "CORS allows every origin",
                               "cors() without options reflects any origin, so any website can call this API.",
                               "Pass an explicit origin allow-list to cors().", rel, line, text.strip()))
        for rel, line, text in fs.grep(r"session\(\s*\{[^}]*secret\s*:\s*['\"][^'\"]+['\"]", files=src):
            out.append(finding("auth.session-secret", Severity.HIGH, "Session secret is hard-coded",
                               "Anyone with the source can forge session cookies.",
                               "Load the session secret from the environment.", rel, line, "session({ secret: '****' })"))
        for rel, line, text in fs.grep(r"cookie\s*:\s*\{[^}]*secure\s*:\s*false", files=src):
            out.append(finding("auth.cookie-flags", Severity.MEDIUM, "Session cookie is sent over plain HTTP",
                               "secure: false lets the session cookie travel unencrypted.",
                               "Set cookie.secure to true in production and keep httpOnly/sameSite enabled.",
                               rel, line, text.strip()))
        if src and not has_dep(deps, "passport", "jsonwebtoken", "express-jwt", "express-session", "jose",
                               "express-oauth2-jwt-bearer", "@clerk/express", "firebase-admin", "better-auth"):
            out.append(finding("auth.no-framework", Severity.MEDIUM, "No authentication library found",
                               "No JWT, session or passport dependency was detected.",
                               "Protect non-public routes with an authentication middleware."))
        return out
