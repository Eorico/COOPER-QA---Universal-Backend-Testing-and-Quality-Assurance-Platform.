from __future__ import annotations

import re

from adapters.base_adapter import BaseAdapter, decl_block, finding, join_path, line_of
from adapters.express.adapter import node_test_plan
from adapters.manifests import has_dep, node_deps
from core.models import Endpoint, Severity

_CONTROLLER = re.compile(r"@Controller\(\s*(?:['\"`]([^'\"`]*)['\"`]|\{[^}]*path\s*:\s*['\"`]([^'\"`]*)['\"`])?")
_METHOD = re.compile(r"@(Get|Post|Put|Delete|Patch)\(\s*(?:['\"`]([^'\"`]*)['\"`])?\s*\)")


class NestJSAdapter(BaseAdapter):
    id = "nestjs"
    name = "NestJS"
    language = "TypeScript"
    source_exts = (".ts", ".js")
    test_path_pattern = r"(^|/)(tests?|__tests__|e2e)/|\.(test|spec|e2e-spec)\.[jt]s$"
    auth_marker = r"@UseGuards\(|@Roles\(|@Auth\("
    layer_patterns = {
        "controllers": r"\.controller\.[jt]s$|\.resolver\.[jt]s$|\.gateway\.[jt]s$",
        "services": r"\.service\.[jt]s$|/use-?cases?/",
        "repositories": r"\.repository\.[jt]s$|repositor",
        "entities": r"\.entity\.[jt]s$|/entit(y|ies)/",
        "models": r"\.model\.[jt]s$|\.schema\.[jt]s$|/models?/",
        "dtos": r"\.dto\.[jt]s$|/dto/",
        "middleware": r"\.(middleware|guard|interceptor|pipe|filter)\.[jt]s$",
        "configuration": r"\.module\.[jt]s$|/config|(^|/)main\.[jt]s$",
        "authentication": r"auth|\.guard\.[jt]s$|\.strategy\.[jt]s$|jwt|passport",
    }

    def detect(self, fs):
        if has_dep(node_deps(fs), "@nestjs/core"):
            return 0.96
        if fs.contains(r"from ['\"]@nestjs/common['\"]", exts=(".ts",)):
            return 0.85
        return 0.0

    def dependencies(self, fs):
        return node_deps(fs)

    def discover_endpoints(self, fs):
        global_prefix = ""
        global_guard = False
        for rel in fs.matching(r"(^|/)main\.[jt]s$") + fs.matching(r"app\.module\.[jt]s$"):
            text = fs.text(rel)
            m = re.search(r"setGlobalPrefix\(\s*['\"`]([^'\"`]+)", text)
            if m:
                global_prefix = m.group(1)
            if re.search(r"useGlobalGuards\(|APP_GUARD", text):
                global_guard = True
        endpoints = []
        for rel in self.source_files(fs):
            text = fs.text(rel)
            ctrl = _CONTROLLER.search(text)
            if not ctrl:
                continue
            prefix = ctrl.group(1) or ctrl.group(2) or ""
            class_pos = text.find("class ", ctrl.end())
            head = text[: class_pos if class_pos != -1 else ctrl.end()]
            class_guard = bool(re.search(self.auth_marker, head))
            for m in _METHOD.finditer(text):
                near = decl_block(text, m.start(), m.end())
                if "@Public()" in near or "@SkipAuth()" in near:
                    protected = False
                else:
                    protected = global_guard or class_guard or bool(re.search(self.auth_marker, near))
                endpoints.append(Endpoint(m.group(1).upper(), join_path(global_prefix, prefix, m.group(2) or ""),
                                          rel, line_of(text, m.start()), protected))
        return endpoints

    def test_plan(self, fs):
        return node_test_plan(fs)

    def validate(self, fs):
        out = []
        deps = self.dependencies(fs)
        src = self.source_files(fs)
        if not has_dep(deps, "helmet", "@fastify/helmet"):
            out.append(finding("security.headers", Severity.MEDIUM, "helmet is not installed",
                               "No security headers are added to responses (CSP, HSTS, X-Content-Type-Options, frame options).",
                               "Install helmet and call app.use(helmet()) in main.ts."))
        for rel, line, text in fs.grep(r"enableCors\(\s*\)|cors\s*:\s*true|origin\s*:\s*(['\"]\*['\"]|true)", files=src):
            out.append(finding("security.cors", Severity.MEDIUM, "CORS allows every origin",
                               "enableCors() without options accepts requests from any website.",
                               "Pass an explicit origin allow-list to enableCors().", rel, line, text.strip()))
        if src and not fs.contains(r"ValidationPipe", files=src):
            out.append(finding("security.validation", Severity.MEDIUM, "No ValidationPipe is registered",
                               "DTO decorators are not enforced, so request bodies reach handlers unvalidated.",
                               "Call app.useGlobalPipes(new ValidationPipe({ whitelist: true })) in main.ts."))
        if not has_dep(deps, "@nestjs/throttler", "express-rate-limit", "rate-limiter-flexible"):
            out.append(finding("security.rate-limit", Severity.LOW, "No rate-limiting package found",
                               "Login and other expensive endpoints can be hammered without restriction.",
                               "Add @nestjs/throttler and apply ThrottlerGuard."))
        if src and not fs.contains(r"@UseGuards\(|APP_GUARD|useGlobalGuards\(", files=src):
            out.append(finding("auth.no-framework", Severity.MEDIUM, "No guards are applied",
                               "No controller or global guard was found, so every route is public.",
                               "Protect routes with an AuthGuard (for example @nestjs/passport's JwtAuthGuard)."))
        for rel, line, text in fs.grep(r"ignoreExpiration\s*:\s*true", files=src):
            out.append(finding("auth.jwt-validation", Severity.HIGH, "JWT expiration is ignored",
                               "Expired tokens stay valid forever.",
                               "Set ignoreExpiration to false in the JWT strategy.", rel, line, text.strip()))
        return out
