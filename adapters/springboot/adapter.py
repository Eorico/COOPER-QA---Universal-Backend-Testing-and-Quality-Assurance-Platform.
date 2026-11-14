from __future__ import annotations

import re

from adapters.base_adapter import BaseAdapter, decl_block, finding, join_path, line_of
from adapters.manifests import has_dep, maven_deps
from core.models import Endpoint, Severity, TestPlan

_CLASS_MAP = re.compile(r'@RequestMapping\(\s*(?:(?:value|path)\s*=\s*)?\{?\s*"([^"]*)"')
_METHOD_MAP = re.compile(r'@(Get|Post|Put|Delete|Patch)Mapping\b(?:\(\s*(?:(?:value|path)\s*=\s*)?\{?\s*"([^"]*)")?')
_REQ_METHOD = re.compile(r'@RequestMapping\([^)]*"([^"]*)"[^)]*RequestMethod\.(GET|POST|PUT|DELETE|PATCH)')


class SpringBootAdapter(BaseAdapter):
    id = "springboot"
    name = "Spring Boot"
    language = "Java"
    source_exts = (".java", ".kt")
    test_path_pattern = r"(^|/)src/test/|Tests?\.(java|kt)$|IT\.(java|kt)$"
    auth_marker = r"@PreAuthorize|@Secured|@RolesAllowed|@AuthenticationPrincipal"

    def detect(self, fs):
        for name in ("pom.xml", "build.gradle", "build.gradle.kts"):
            for rel in fs.find(name)[:4]:
                if "spring-boot" in fs.text(rel) or "org.springframework.boot" in fs.text(rel):
                    return 0.95
        if fs.contains(r"@SpringBootApplication", exts=self.source_exts):
            return 0.9
        return 0.0

    def detect_language(self, fs):
        return "Kotlin" if len(fs.with_ext(".kt")) > len(fs.with_ext(".java")) else "Java"

    def dependencies(self, fs):
        return maven_deps(fs)

    def discover_endpoints(self, fs):
        endpoints = []
        for rel in self.source_files(fs):
            text = fs.text(rel)
            if "Mapping" not in text:
                continue
            class_pos = re.search(r"\b(class|interface)\s+\w+", text)
            prefix = ""
            class_protected = False
            if class_pos:
                head = text[: class_pos.start()]
                m = _CLASS_MAP.search(head)
                prefix = m.group(1) if m else ""
                class_protected = bool(re.search(self.auth_marker, head))
            for m in _METHOD_MAP.finditer(text):
                endpoints.append(Endpoint(m.group(1).upper(), join_path(prefix, m.group(2) or ""), rel,
                                          line_of(text, m.start()),
                                          class_protected or bool(re.search(self.auth_marker, decl_block(text, m.start(), m.end())))))
            for m in _REQ_METHOD.finditer(text):
                if class_pos and m.start() > class_pos.start():
                    endpoints.append(Endpoint(m.group(2), join_path(prefix, m.group(1)), rel, line_of(text, m.start()),
                                              class_protected or bool(re.search(self.auth_marker, decl_block(text, m.start(), m.end())))))
        # A security filter chain ending in anyRequest().authenticated() protects everything by default.
        if fs.contains(r"anyRequest\(\)\s*\.authenticated\(\)", exts=self.source_exts):
            for e in endpoints:
                e.protected = True
        return endpoints

    def test_plan(self, fs):
        if fs.find("pom.xml"):
            return TestPlan(
                image="maven:3.9-eclipse-temurin-21",
                install_cmd="mvn -q -B -Dmaven.repo.local=/deps -DskipTests dependency:go-offline test-compile",
                test_cmd="mvn -B -o -Dmaven.repo.local=/deps test",
                junit_globs=["**/target/surefire-reports/TEST-*.xml"],
                coverage_globs=["**/target/site/jacoco/jacoco.xml"],
                notes=["Coverage is only available when the project configures the JaCoCo plugin."],
            )
        if fs.find("build.gradle") or fs.find("build.gradle.kts"):
            return TestPlan(
                image="gradle:8-jdk21",
                install_cmd="gradle --no-daemon -g /deps testClasses",
                test_cmd="gradle --no-daemon --offline -g /deps test",
                env={"GRADLE_USER_HOME": "/deps"},
                junit_globs=["**/build/test-results/test/TEST-*.xml"],
                coverage_globs=["**/build/reports/jacoco/test/jacocoTestReport.xml"],
                notes=["Coverage is only available when the project applies the JaCoCo plugin."],
            )
        return None

    def validate(self, fs):
        out = []
        deps = self.dependencies(fs)
        props = fs.matching(r"application[^/]*\.(properties|ya?ml)$")
        for rel, line, text in fs.grep(r"management\.endpoints\.web\.exposure\.include\s*[=:]\s*[\"']?\*", files=props):
            out.append(finding("config.actuator", Severity.HIGH, "All Actuator endpoints are exposed",
                               "Exposing every Actuator endpoint publishes environment values, heap dumps and "
                               "shutdown controls over HTTP.",
                               "Expose only 'health' and 'info', and protect the rest with Spring Security.",
                               rel, line, text.strip()))
        for rel, line, text in fs.grep(r"ddl-auto\s*[=:]\s*(create-drop|create|update)\b", files=props):
            out.append(finding("config.ddl-auto", Severity.MEDIUM, "Hibernate manages the schema automatically",
                               "ddl-auto create/update can drop or alter tables when the application starts.",
                               "Use 'validate' or 'none' outside local development and manage schema with migrations.",
                               rel, line, text.strip()))
        for rel, line, text in fs.grep(r"h2\.console\.enabled\s*[=:]\s*true", files=props):
            out.append(finding("config.h2-console", Severity.MEDIUM, "H2 web console is enabled",
                               "The H2 console gives interactive SQL access to anyone who can reach it.",
                               "Disable the console outside local development.", rel, line, text.strip()))
        for rel, line, text in fs.grep(r"csrf\([^)]*\)\s*\.disable\(\)|csrf\(\s*\w+\s*->\s*\w+\.disable\(\)|"
                                       r"csrf\(AbstractHttpConfigurer::disable\)", exts=self.source_exts):
            out.append(finding("security.csrf", Severity.LOW, "CSRF protection is disabled",
                               "Acceptable for stateless token APIs, dangerous when cookies or sessions authenticate users.",
                               "Keep CSRF enabled for any cookie-authenticated endpoint.", rel, line, text.strip()))
        if not has_dep(deps, "spring-boot-starter-security", "spring-security-core", "spring-security-web"):
            out.append(finding("auth.no-framework", Severity.MEDIUM, "Spring Security is not a dependency",
                               "No authentication framework was found, so endpoints are likely public.",
                               "Add spring-boot-starter-security and define a SecurityFilterChain."))
        if not has_dep(deps, "spring-boot-starter-test", "junit-jupiter", "junit"):
            out.append(finding("layer.no-test-deps", Severity.LOW, "No test framework dependency declared",
                               "The build has no JUnit / spring-boot-starter-test dependency.",
                               "Add spring-boot-starter-test with test scope."))
        return out
