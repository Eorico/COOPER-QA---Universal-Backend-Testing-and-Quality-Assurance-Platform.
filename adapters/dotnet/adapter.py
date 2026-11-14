from __future__ import annotations

import re

from adapters.base_adapter import BaseAdapter, decl_block, finding, join_path, line_of
from adapters.manifests import nuget_deps
from core.models import Endpoint, Severity, TestPlan

_ROUTE = re.compile(r'\[Route\("([^"]*)"\)\]')
_HTTP = re.compile(r'\[Http(Get|Post|Put|Delete|Patch)(?:\(\s*"([^"]*)"[^)]*\))?')
_MINIMAL = re.compile(r'\.Map(Get|Post|Put|Delete|Patch)\(\s*"([^"]*)"')


class DotNetAdapter(BaseAdapter):
    id = "dotnet"
    name = "ASP.NET Core"
    language = "C#"
    source_exts = (".cs",)
    test_path_pattern = r"(^|/)[^/]*tests?[^/]*/|Tests?\.cs$"
    auth_marker = r"\[Authorize|RequireAuthorization\("
    layer_patterns = {
        "configuration": r"startup\.cs$|program\.cs$|/config|options\.cs$|settings",
        "database": r"dbcontext|/data/|migration|/persistence/",
    }

    def detect(self, fs):
        projects = fs.with_ext(".csproj")
        for rel in projects[:10]:
            text = fs.text(rel)
            if "Microsoft.NET.Sdk.Web" in text or "Microsoft.AspNetCore" in text:
                return 0.95
        return 0.45 if projects else 0.0

    def dependencies(self, fs):
        return nuget_deps(fs)

    def discover_endpoints(self, fs):
        endpoints = []
        for rel in self.source_files(fs):
            text = fs.text(rel)
            for m in _MINIMAL.finditer(text):
                end = text.find(";", m.start())
                stmt = text[m.start(): end if end != -1 else m.start() + 300]
                endpoints.append(Endpoint(m.group(1).upper(), join_path(m.group(2)), rel, line_of(text, m.start()),
                                          "RequireAuthorization" in stmt))
            cls = re.search(r"class\s+(\w+?)(Controller)?\b", text)
            if not cls or "[Http" not in text:
                continue
            head = text[: cls.start()]
            route = _ROUTE.search(head)
            prefix = (route.group(1) if route else "").replace("[controller]", cls.group(1))
            class_auth = "[Authorize" in head
            for m in _HTTP.finditer(text):
                near = decl_block(text, m.start(), m.end())
                protected = False if "[AllowAnonymous" in near else (class_auth or "[Authorize" in near)
                path = (m.group(2) or "").replace("[controller]", cls.group(1))
                full = join_path(path.lstrip("~")) if path.startswith(("/", "~/")) else join_path(prefix, path)
                endpoints.append(Endpoint(m.group(1).upper(), full, rel, line_of(text, m.start()), protected))
        return endpoints

    def test_plan(self, fs):
        return TestPlan(
            image="mcr.microsoft.com/dotnet/sdk:8.0",
            install_cmd="dotnet restore",
            test_cmd='dotnet test --no-restore --logger "trx;LogFileName=results.trx" --results-directory /out '
                     '--collect:"XPlat Code Coverage"',
            env={"NUGET_PACKAGES": "/deps", "DOTNET_CLI_HOME": "/tmp", "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
                 "DOTNET_NOLOGO": "1"},
            coverage_globs=["**/coverage.cobertura.xml"],
            notes=["Coverage requires the coverlet.collector package in the test project."],
        )

    def validate(self, fs):
        out = []
        src = self.source_files(fs)
        startup = [f for f in src if re.search(r"(program|startup)\.cs$", f, re.I)]
        joined = "\n".join(fs.text(f) for f in startup)
        if startup:
            if "UseHttpsRedirection" not in joined:
                out.append(finding("security.https", Severity.LOW, "HTTPS redirection is not enabled",
                                   "app.UseHttpsRedirection() is missing, so plain HTTP requests are served as-is.",
                                   "Call app.UseHttpsRedirection() (or terminate TLS at a proxy that redirects).", startup[0]))
            if "UseHsts" not in joined:
                out.append(finding("security.hsts", Severity.LOW, "HSTS is not enabled",
                                   "Browsers are not told to always use HTTPS for this site.",
                                   "Call app.UseHsts() outside development.", startup[0]))
            if "UseAuthentication" not in joined and "AddAuthentication" not in joined:
                out.append(finding("auth.no-framework", Severity.MEDIUM, "Authentication middleware is not configured",
                                   "Neither AddAuthentication nor UseAuthentication was found.",
                                   "Register an authentication scheme and call UseAuthentication/UseAuthorization.",
                                   startup[0]))
            if "UseDeveloperExceptionPage()" in joined and "IsDevelopment()" not in joined:
                out.append(finding("config.debug", Severity.MEDIUM, "Developer exception page is always on",
                                   "Full stack traces are returned to clients in every environment.",
                                   "Wrap UseDeveloperExceptionPage() in an env.IsDevelopment() check.", startup[0]))
        for rel, line, text in fs.grep(r"AllowAnyOrigin\(\)", files=src):
            out.append(finding("security.cors", Severity.MEDIUM, "CORS policy allows any origin",
                               "Any website can call this API from a visitor's browser.",
                               "Use WithOrigins(...) with the exact front-end origins.", rel, line, text.strip()))
        for rel, line, text in fs.grep(r"ValidateIssuerSigningKey\s*=\s*false|ValidateLifetime\s*=\s*false|"
                                       r"RequireHttpsMetadata\s*=\s*false", files=src):
            out.append(finding("auth.jwt-validation", Severity.HIGH, "JWT validation is weakened",
                               "Disabling signature, lifetime or HTTPS metadata checks lets forged or expired tokens through.",
                               "Keep ValidateIssuerSigningKey, ValidateLifetime and RequireHttpsMetadata enabled.",
                               rel, line, text.strip()))
        return out
