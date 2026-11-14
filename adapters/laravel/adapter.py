from __future__ import annotations

import re

from adapters.base_adapter import BaseAdapter, finding, join_path, line_of
from adapters.manifests import composer_deps, has_dep
from core.models import Endpoint, Severity, TestPlan

_ROUTE = re.compile(r"Route::(get|post|put|patch|delete|any)\(\s*['\"]([^'\"]*)['\"]", re.I)
_RESOURCE = re.compile(r"Route::(apiResource|resource)\(\s*['\"]([^'\"]+)['\"]", re.I)
_AUTH = r"middleware\(\s*\[?[^)]*['\"](auth|can:|verified|role|permission)"


class LaravelAdapter(BaseAdapter):
    id = "laravel"
    name = "Laravel"
    language = "PHP"
    source_exts = (".php",)
    test_path_pattern = r"(^|/)tests?/|Test\.php$"
    auth_marker = _AUTH
    layer_patterns = {
        "controllers": r"/controllers?/|controller\.php$|(^|/)routes/",
        "models": r"/models?/",
        "dtos": r"/requests/|/resources/[^/]+\.php$|dto",
        "configuration": r"(^|/)config/|(^|/)bootstrap/",
        "repositories": r"repositor",
        "authentication": r"auth|/policies/|/guards?/|sanctum|passport",
    }

    def detect(self, fs):
        composer = fs.find("composer.json")
        if composer and "laravel/framework" in fs.text(composer[0]):
            return 0.96
        if fs.find("artisan"):
            return 0.8
        return 0.0

    def dependencies(self, fs):
        return composer_deps(fs)

    def discover_endpoints(self, fs):
        endpoints = []
        for rel in fs.matching(r"(^|/)routes/[^/]+\.php$"):
            text = fs.text(rel)
            prefix = "/api" if rel.endswith("api.php") else ""
            for m in _ROUTE.finditer(text):
                line_end = text.find(";", m.start())
                stmt = text[m.start(): line_end if line_end != -1 else m.start() + 300]
                protected = bool(re.search(_AUTH, stmt)) or self._in_auth_group(text, m.start())
                method = "GET" if m.group(1).lower() == "any" else m.group(1).upper()
                endpoints.append(Endpoint(method, join_path(prefix, m.group(2)), rel, line_of(text, m.start()), protected))
            for m in _RESOURCE.finditer(text):
                base = join_path(prefix, m.group(2))
                line = line_of(text, m.start())
                line_end = text.find(";", m.start())
                stmt = text[m.start(): line_end if line_end != -1 else m.start() + 300]
                p = bool(re.search(_AUTH, stmt)) or self._in_auth_group(text, m.start())
                for method, path in (("GET", base), ("POST", base), ("GET", base + "/{id}"),
                                     ("PUT", base + "/{id}"), ("DELETE", base + "/{id}")):
                    endpoints.append(Endpoint(method, path, rel, line, p))
        return endpoints

    @staticmethod
    def _in_auth_group(text: str, pos: int) -> bool:
        """True when an enclosing Route::middleware(...)->group() mentions an auth guard."""
        for m in re.finditer(r"Route::middleware\(\s*\[?([^)]*)\)[^;{]*group\(\s*function[^{]*\{", text[:pos]):
            body = text[m.end(): pos]
            if body.count("{") - body.count("}") >= 0 and "auth" in m.group(1):
                return True
        return False

    def test_plan(self, fs):
        return TestPlan(
            image="composer:2",
            install_cmd="composer install --no-interaction --no-progress --ignore-platform-reqs --no-scripts",
            test_cmd="php vendor/bin/phpunit --log-junit /out/junit.xml",
            env={"COMPOSER_HOME": "/tmp/composer", "COMPOSER_CACHE_DIR": "/deps", "APP_ENV": "testing",
                 "COMPOSER_ALLOW_SUPERUSER": "1"},
            notes=["Tests that need a database or PHP extensions missing from the composer image will fail."],
        )

    def validate(self, fs):
        out = []
        src = self.source_files(fs)
        for rel in fs.matching(r"(^|/)\.env$"):
            text = fs.text(rel)
            m = re.search(r"^APP_DEBUG\s*=\s*true", text, re.M | re.I)
            if m:
                out.append(finding("config.debug", Severity.MEDIUM, "APP_DEBUG is enabled",
                                   "Laravel's debug page exposes environment variables and stack traces.",
                                   "Set APP_DEBUG=false outside local development.", rel, line_of(text, m.start()),
                                   "APP_DEBUG=true"))
        for rel, line, text in fs.grep(r"protected\s+\$guarded\s*=\s*\[\s*\]", files=src):
            out.append(finding("security.mass-assignment", Severity.MEDIUM, "Model allows mass assignment of every column",
                               "$guarded = [] lets request input set any attribute, including roles or flags.",
                               "Define an explicit $fillable list.", rel, line, text.strip()))
        for rel, line, text in fs.grep(r"\$except\s*=\s*\[\s*['\"]\*['\"]", files=src):
            out.append(finding("security.csrf", Severity.HIGH, "CSRF verification is disabled for all routes",
                               "The VerifyCsrfToken middleware excludes every URI.",
                               "Remove the wildcard and only exclude webhook endpoints that verify signatures.",
                               rel, line, text.strip()))
        for rel, line, text in fs.grep(r"['\"]allowed_origins['\"]\s*=>\s*\[\s*['\"]\*['\"]",
                                       files=fs.matching(r"config/cors\.php$")):
            out.append(finding("security.cors", Severity.MEDIUM, "CORS allows every origin",
                               "Any website can call this API from a visitor's browser.",
                               "List the exact front-end origins in config/cors.php.", rel, line, text.strip()))
        if not has_dep(self.dependencies(fs), "laravel/sanctum", "laravel/passport", "tymon/jwt-auth",
                       "php-open-source-saver/jwt-auth", "laravel/fortify", "laravel/breeze", "laravel/jetstream"):
            if not fs.contains(r"Auth::|auth\(\)->", files=src):
                out.append(finding("auth.no-framework", Severity.MEDIUM, "No authentication package or guard usage found",
                                   "Neither Sanctum/Passport nor Auth facade usage was detected.",
                                   "Protect API routes with auth:sanctum or another guard."))
        return out
