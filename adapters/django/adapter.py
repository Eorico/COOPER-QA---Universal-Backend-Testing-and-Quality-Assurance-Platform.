from __future__ import annotations

import re

from adapters.base_adapter import BaseAdapter, finding, join_path, line_of
from adapters.fastapi.adapter import python_test_plan
from adapters.manifests import has_dep, python_deps
from core.models import Endpoint, Severity

_PATH = re.compile(r"\b(?:path|re_path|url)\(\s*r?[\"']([^\"']*)[\"']\s*,\s*([^\n]*)")
_INCLUDE = re.compile(r"include\(\s*\(?\s*[\"']([\w.]+)[\"']")


class DjangoAdapter(BaseAdapter):
    id = "django"
    name = "Django"
    language = "Python"
    source_exts = (".py",)
    test_path_pattern = r"(^|/)tests?/|(^|/)tests?(_[^/]*)?\.py$|(^|/)test_[^/]+\.py$|_test\.py$|(^|/)conftest\.py$"
    layer_patterns = {
        "controllers": r"/views?(/|\.py$)|viewsets?|/urls\.py$|/api/|controller",
        "dtos": r"serializer|/forms?(/|\.py$)|dto|/schemas?(/|\.)",
        "models": r"/models?(/|\.py$)",
        "configuration": r"settings|/config|/wsgi\.py$|/asgi\.py$|(^|/)manage\.py$",
        "repositories": r"repositor|/managers?(/|\.py$)|/querysets?(/|\.py$)|/selectors?(/|\.py$)",
    }

    def detect(self, fs):
        for rel in fs.find("manage.py")[:3]:
            if "django" in fs.text(rel).lower():
                return 0.96
        if has_dep(python_deps(fs), "django"):
            return 0.85
        return 0.0

    def dependencies(self, fs):
        return python_deps(fs)

    def _settings(self, fs) -> list[str]:
        return [f for f in fs.matching(r"settings[^/]*\.py$|settings/[^/]+\.py$") if not self.is_test_file(f)]

    def discover_endpoints(self, fs):
        url_files = [f for f in self.source_files(fs) if f.endswith("urls.py") or "/urls/" in f]
        includes: list[tuple[str, str, str]] = []  # (file that includes, included module, prefix)
        for rel in url_files:
            for m in _PATH.finditer(fs.text(rel)):
                inc = _INCLUDE.search(m.group(2))
                if inc:
                    includes.append((rel, inc.group(1), m.group(1)))
        protected_default = any(
            re.search(r"DEFAULT_PERMISSION_CLASSES[^\]]*IsAuthenticated", fs.text(s), re.S) for s in self._settings(fs))

        def prefix_for(rel: str, depth: int = 0) -> str:
            module = rel[:-3].replace("/", ".")
            for parent, target, prefix in includes:
                if module.endswith(target) and parent != rel and depth < 4:
                    return join_path(prefix_for(parent, depth + 1), prefix)
            return ""

        endpoints = []
        for rel in url_files:
            prefix = prefix_for(rel)
            text = fs.text(rel)
            for m in _PATH.finditer(text):
                if _INCLUDE.search(m.group(2)):
                    continue
                route = m.group(1).lstrip("^").rstrip("$")
                protected = True if re.search(r"login_required|permission_required", m.group(2)) else (
                    True if protected_default else None)
                endpoints.append(Endpoint("GET", join_path(prefix, route), rel, line_of(text, m.start()), protected))
            for m in re.finditer(r"\.register\(\s*r?[\"']([^\"']+)[\"']", text):  # DRF routers
                base = join_path(prefix, m.group(1))
                line = line_of(text, m.start())
                p = True if protected_default else None
                endpoints += [Endpoint("GET", base, rel, line, p), Endpoint("POST", base, rel, line, p),
                              Endpoint("GET", base + "/{id}", rel, line, p), Endpoint("PUT", base + "/{id}", rel, line, p),
                              Endpoint("DELETE", base + "/{id}", rel, line, p)]
        return endpoints

    def test_plan(self, fs):
        uses_pytest = has_dep(self.dependencies(fs), "pytest", "pytest-django") or bool(fs.find("pytest.ini"))
        return python_test_plan(fs, "pytest" if uses_pytest else "django")

    def validate(self, fs):
        out = []
        settings = self._settings(fs)
        if not settings:
            return out
        joined = "\n".join(fs.text(s) for s in settings)
        for rel, line, text in fs.grep(r"(?m)^\s*DEBUG\s*=\s*True\b", files=settings):
            out.append(finding("config.debug", Severity.HIGH, "DEBUG is hard-coded to True",
                               "With DEBUG on, Django shows settings, SQL and stack traces to any visitor that triggers an error.",
                               "Read DEBUG from the environment and default it to False.", rel, line, text.strip()))
        for rel, line, text in fs.grep(r"(?m)^\s*SECRET_KEY\s*=\s*[\"'][^\"']{8,}[\"']", files=settings):
            out.append(finding("config.secret-key", Severity.HIGH, "SECRET_KEY is hard-coded",
                               "Anyone with the source can forge sessions, password-reset links and signed data.",
                               "Load SECRET_KEY from the environment or a secrets manager and rotate the current key.",
                               rel, line, "SECRET_KEY = '****'"))
        for rel, line, text in fs.grep(r"(?m)^\s*ALLOWED_HOSTS\s*=\s*\[\s*[\"']\*[\"']", files=settings):
            out.append(finding("config.allowed-hosts", Severity.MEDIUM, "ALLOWED_HOSTS accepts any host",
                               "A wildcard disables Django's Host header validation.",
                               "List the real hostnames the site is served from.", rel, line, text.strip()))
        for rel, line, text in fs.grep(r"CORS_(ORIGIN_)?ALLOW_ALL(_ORIGINS)?\s*=\s*True", files=settings):
            out.append(finding("security.cors", Severity.MEDIUM, "CORS allows every origin",
                               "Any website can call this API from a visitor's browser.",
                               "Use CORS_ALLOWED_ORIGINS with an explicit list.", rel, line, text.strip()))
        for mw, title in (("SecurityMiddleware", "SecurityMiddleware is not installed"),
                          ("CsrfViewMiddleware", "CSRF middleware is not installed"),
                          ("XFrameOptionsMiddleware", "Clickjacking middleware is not installed")):
            if "MIDDLEWARE" in joined and mw not in joined:
                out.append(finding("security.middleware", Severity.MEDIUM, title,
                                   f"Django's {mw} is missing from MIDDLEWARE.",
                                   f"Add {mw} to the MIDDLEWARE setting.", settings[0]))
        missing = [k for k in ("SECURE_SSL_REDIRECT", "SECURE_HSTS_SECONDS", "SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE")
                   if k not in joined]
        if missing:
            out.append(finding("security.transport", Severity.LOW, "Transport security settings are not configured",
                               "Missing: " + ", ".join(missing) + ". Cookies and requests may travel over plain HTTP.",
                               "Set these to secure values for production (see `manage.py check --deploy`).",
                               settings[0]))
        if re.search(r"AUTH_PASSWORD_VALIDATORS\s*=\s*\[\s*\]", joined) or "AUTH_PASSWORD_VALIDATORS" not in joined:
            out.append(finding("auth.password-policy", Severity.MEDIUM, "No password validators configured",
                               "Users can choose trivially weak passwords.",
                               "Enable Django's AUTH_PASSWORD_VALIDATORS (length, common-password, numeric checks).",
                               settings[0]))
        for rel, line, text in fs.grep(r"(MD5PasswordHasher|SHA1PasswordHasher|UnsaltedMD5|CryptPasswordHasher)", files=settings):
            out.append(finding("auth.weak-hasher", Severity.HIGH, "Weak password hasher enabled",
                               "MD5/SHA1 password hashes can be cracked quickly.",
                               "Use Argon2, bcrypt or PBKDF2 as the first PASSWORD_HASHERS entry.", rel, line, text.strip()))
        return out
