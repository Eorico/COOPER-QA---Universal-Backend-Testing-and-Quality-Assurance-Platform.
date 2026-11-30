"""User-written test files: model, validation and how they run inside the isolated container.

A custom test must:
  1. be written in the project's language (JavaScript and TypeScript count as one family);
  2. use a test framework (package) the project declares, or that COOPER QA installs in the container;
  3. follow that framework's file naming convention;
  4. parse cleanly (Python: compile(); JavaScript: node --check; PHP: php -l; Java/C#/TypeScript: structural check);
  5. contain at least one test written for that framework;
  6. import only packages that are declared, part of the standard library or part of the project.

Validation never executes the test. Valid tests run only during an assessment, inside the same restricted
Docker container as the project's own unit tests (no network while the tests run).
"""
from __future__ import annotations

import ast
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from utils.security import sanitized_env

FAMILY = {"Python": "Python", "JavaScript": "JavaScript", "TypeScript": "JavaScript", "Java": "Java", "C#": "C#", "PHP": "PHP"}
CUSTOM_DIR = "cooperqa_custom"


@dataclass(frozen=True)
class Framework:
    name: str
    language: str
    packages: tuple[str, ...]          # any of these in the project's dependencies satisfies the requirement
    provided: bool                      # installed by COOPER QA in the container even if not declared
    file_rx: str
    file_hint: str
    usage_rx: str
    usage_hint: str
    template: str


FRAMEWORKS = [
    Framework("pytest", "Python", ("pytest",), True, r"^(test_\w+|\w+_test)\.py$", "test_<name>.py",
              r"^\s*(async\s+)?def\s+test_\w+\s*\(", "a function named test_...",
              'import pytest\n\n\ndef test_example():\n    assert 1 + 1 == 2\n'),
    Framework("unittest", "Python", (), True, r"^(test_\w+|\w+_test)\.py$", "test_<name>.py",
              r"class\s+\w+\(\s*(unittest\.)?TestCase\s*\)[\s\S]*def\s+test_\w+", "a unittest.TestCase class with test_ methods",
              'import unittest\n\n\nclass ExampleTest(unittest.TestCase):\n    def test_example(self):\n        self.assertEqual(1 + 1, 2)\n'),
    Framework("Jest", "JavaScript", ("jest",), False, r"^[\w.\-]+\.(test|spec)\.(m?js|cjs|jsx|ts|tsx)$", "<name>.test.js",
              r"\b(test|it)\s*\(", "test(...) or it(...) calls",
              "test('adds numbers', () => {\n  expect(1 + 1).toBe(2);\n});\n"),
    Framework("Mocha", "JavaScript", ("mocha",), False, r"^[\w.\-]+\.(test|spec)\.(m?js|cjs|ts)$", "<name>.test.js",
              r"\b(it|describe)\s*\(", "describe(...) / it(...) calls",
              "const assert = require('assert');\n\ndescribe('math', () => {\n  it('adds numbers', () => {\n    assert.strictEqual(1 + 1, 2);\n  });\n});\n"),
    Framework("Vitest", "JavaScript", ("vitest",), False, r"^[\w.\-]+\.(test|spec)\.(m?js|ts|tsx)$", "<name>.test.ts",
              r"\b(test|it)\s*\(", "test(...) or it(...) calls",
              "import { test, expect } from 'vitest';\n\ntest('adds numbers', () => {\n  expect(1 + 1).toBe(2);\n});\n"),
    Framework("JUnit 5", "Java", ("junit-jupiter", "spring-boot-starter-test", "junit-jupiter-api", "junit-bom"), False,
              r"^[A-Z]\w*(Test|Tests|IT)\.java$", "<Name>Test.java", r"@Test\b", "methods annotated with @Test",
              "import org.junit.jupiter.api.Test;\nimport static org.junit.jupiter.api.Assertions.assertEquals;\n\n"
              "class ExampleTest {\n    @Test\n    void addsNumbers() {\n        assertEquals(2, 1 + 1);\n    }\n}\n"),
    Framework("JUnit 4", "Java", ("junit",), False, r"^[A-Z]\w*(Test|Tests|IT)\.java$", "<Name>Test.java", r"@Test\b",
              "methods annotated with @Test",
              "import org.junit.Test;\nimport static org.junit.Assert.assertEquals;\n\npublic class ExampleTest {\n"
              "    @Test\n    public void addsNumbers() {\n        assertEquals(2, 1 + 1);\n    }\n}\n"),
    Framework("xUnit", "C#", ("xunit",), False, r"^[A-Z]\w*Tests?\.cs$", "<Name>Tests.cs", r"\[(Fact|Theory)\b",
              "methods marked [Fact] or [Theory]",
              "using Xunit;\n\npublic class ExampleTests\n{\n    [Fact]\n    public void AddsNumbers()\n    {\n        Assert.Equal(2, 1 + 1);\n    }\n}\n"),
    Framework("NUnit", "C#", ("nunit",), False, r"^[A-Z]\w*Tests?\.cs$", "<Name>Tests.cs", r"\[(Test|TestCase)\b",
              "methods marked [Test]",
              "using NUnit.Framework;\n\npublic class ExampleTests\n{\n    [Test]\n    public void AddsNumbers()\n    {\n        Assert.AreEqual(2, 1 + 1);\n    }\n}\n"),
    Framework("MSTest", "C#", ("mstest.testframework", "mstest"), False, r"^[A-Z]\w*Tests?\.cs$", "<Name>Tests.cs",
              r"\[TestMethod\b", "methods marked [TestMethod]",
              "using Microsoft.VisualStudio.TestTools.UnitTesting;\n\n[TestClass]\npublic class ExampleTests\n{\n"
              "    [TestMethod]\n    public void AddsNumbers()\n    {\n        Assert.AreEqual(2, 1 + 1);\n    }\n}\n"),
    Framework("PHPUnit", "PHP", ("phpunit/phpunit", "phpunit"), False, r"^[A-Z]\w*Test\.php$", "<Name>Test.php",
              r"extends\s+\\?(PHPUnit\\Framework\\)?TestCase[\s\S]*(function\s+test\w+|@test|#\[Test\])",
              "a class extending TestCase with test... methods",
              "<?php\n\nuse PHPUnit\\Framework\\TestCase;\n\nclass ExampleTest extends TestCase\n{\n"
              "    public function testAddsNumbers(): void\n    {\n        $this->assertSame(2, 1 + 1);\n    }\n}\n"),
]
BY_NAME = {f.name: f for f in FRAMEWORKS}
NODE_BUILTINS = {"assert", "fs", "path", "os", "http", "https", "url", "util", "crypto", "events", "stream", "child_process",
                 "buffer", "querystring", "zlib", "timers", "net", "dns", "readline", "test", "worker_threads"}


@dataclass
class Check:
    name: str
    ok: Optional[bool]            # None = could not be checked (shown as a warning)
    message: str


@dataclass
class CustomCodeTest:
    name: str = "My test"
    language: str = "Python"
    framework: str = "pytest"
    filename: str = "test_custom.py"
    code: str = ""
    checks: list[Check] = field(default_factory=list)
    valid: bool = False
    include: bool = True
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])

    @property
    def fw(self) -> Framework:
        return BY_NAME[self.framework]


def frameworks_for(language: str) -> list[Framework]:
    fam = FAMILY.get(language, language)
    return [f for f in FRAMEWORKS if f.language == fam]


def _dep_names(project) -> set[str]:
    return {d.name.lower() for d in getattr(project, "dependencies", [])}


def _strip_comments(code: str, language: str) -> str:
    if language == "Python":
        return re.sub(r"#[^\n]*", "", code)
    code = re.sub(r"/\*[\s\S]*?\*/", "", code)
    return re.sub(r"(?<!:)//[^\n]*", "", code)


def _balanced(code: str) -> Optional[str]:
    text = re.sub(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`", "\"\"", _strip_comments(code, "x"))
    stack, pairs = [], {")": "(", "]": "[", "}": "{"}
    for i, ch in enumerate(text):
        if ch in "([{":
            stack.append((ch, i))
        elif ch in ")]}":
            if not stack or stack[-1][0] != pairs[ch]:
                line = text[:i].count("\n") + 1
                return f"Unexpected '{ch}' on line {line}"
            stack.pop()
    if stack:
        return f"'{stack[-1][0]}' opened on line {text[:stack[-1][1]].count(chr(10)) + 1} is never closed"
    return None


def _run_tool(cmd: list[str], filename: str, code: str) -> tuple[Optional[bool], str]:
    tool = shutil.which(cmd[0])
    if not tool:
        return None, f"{cmd[0]} is not installed here, so the syntax will be checked in the container"
    with tempfile.TemporaryDirectory(prefix="cooperqa_check_") as tmp:
        path = Path(tmp) / filename
        path.write_text(code, encoding="utf-8")
        try:
            proc = subprocess.run([tool, *cmd[1:], str(path)], capture_output=True, text=True, timeout=30,
                                  env=sanitized_env(), cwd=tmp)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return None, f"{cmd[0]} could not run: {exc}"
        out = (proc.stdout + proc.stderr).replace(str(path), filename).strip()
        return proc.returncode == 0, out[:400] or "OK"


def python_imports(code: str) -> set[str]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return set()
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module.split(".")[0])
    return names


def js_imports(code: str) -> set[str]:
    found = set(re.findall(r"""(?:import\s[^'"]*?from\s*|import\s*\(\s*|require\s*\(\s*)['"]([^'"]+)['"]""", code))
    found |= set(re.findall(r"""^\s*import\s+['"]([^'"]+)['"]""", code, re.M))
    out = set()
    for spec in found:
        if spec.startswith((".", "/")) or spec.startswith("node:"):
            continue
        parts = spec.split("/")
        out.add("/".join(parts[:2]) if spec.startswith("@") else parts[0])
    return out


def validate(test: CustomCodeTest, project) -> list[Check]:
    """Run every check. ``project`` is the loaded ProjectInfo (or None)."""
    checks: list[Check] = []
    fw = BY_NAME.get(test.framework)
    language = test.language
    project_lang = getattr(project, "language", "") if project else ""
    if project is None:
        checks.append(Check("Project loaded", False, "Load a project first; tests are validated against it."))
        return checks
    same = FAMILY.get(language) == FAMILY.get(project_lang) and project_lang in FAMILY
    checks.append(Check("Language matches the project", same,
                        f"{language} test for a {project_lang} project" if same else
                        f"The project is written in {project_lang or 'an undetected language'}; a {language} test cannot run "
                        "against it. Choose the project's language."))
    if language == "TypeScript" and project_lang == "JavaScript" and "typescript" not in _dep_names(project):
        checks.append(Check("TypeScript is available", False, "The project does not declare 'typescript'; write the test in JavaScript."))
    if fw is None or fw.language != FAMILY.get(language):
        checks.append(Check("Test framework fits the language", False, f"{test.framework} is not a {language} test framework."))
        test.checks, test.valid = checks, False
        return checks
    deps = _dep_names(project)
    declared = next((p for p in fw.packages if any(d == p or d.endswith("/" + p) or d.startswith(p) for d in deps)), None)
    if declared:
        checks.append(Check("Test package is declared", True, f"'{declared}' is in the project's dependencies"))
    elif fw.provided:
        checks.append(Check("Test package is available", True, f"{fw.name} is provided by COOPER QA's Python test container"))
    else:
        manifest = {"JavaScript": "package.json (devDependencies)", "Java": "pom.xml / build.gradle",
                    "C#": "the test project's .csproj", "PHP": "composer.json (require-dev)"}[fw.language]
        checks.append(Check("Test package is declared", False,
                            f"{fw.name} needs '{fw.packages[0]}' in {manifest}. Add it to the project, or pick the framework "
                            "the project already uses."))
    name_ok = bool(re.match(fw.file_rx, test.filename))
    checks.append(Check("File name follows the convention", name_ok,
                        test.filename if name_ok else f"{fw.name} expects a file named like {fw.file_hint}"))
    code = test.code
    if not code.strip():
        checks.append(Check("Code is present", False, "The test file is empty"))
        test.checks, test.valid = checks, False
        return checks
    if fw.language == "Python":
        try:
            compile(code, test.filename, "exec")
            checks.append(Check("Syntax", True, "Python parses the file without errors"))
        except SyntaxError as exc:
            checks.append(Check("Syntax", False, f"Line {exc.lineno}: {exc.msg}"))
    elif fw.language == "JavaScript" and test.filename.endswith((".js", ".cjs", ".mjs")):
        ok, msg = _run_tool(["node", "--check"], test.filename, code)
        checks.append(Check("Syntax", ok, msg if ok is not None else msg))
    elif fw.language == "PHP":
        ok, msg = _run_tool(["php", "-l"], test.filename, code)
        checks.append(Check("Syntax", ok, msg))
    else:
        problem = _balanced(code)
        checks.append(Check("Syntax (structure)", problem is None, problem or
                            "Brackets and braces balance; the full compile happens in the container"))
    stripped = _strip_comments(code, fw.language)
    uses = bool(re.search(fw.usage_rx, stripped, re.M))
    checks.append(Check(f"Uses {fw.name}", uses, f"Found {fw.usage_hint}" if uses else f"No {fw.usage_hint} found"))
    if fw.language == "Java":
        cls = re.search(r"\bclass\s+(\w+)", stripped)
        expected = test.filename.rsplit(".", 1)[0]
        checks.append(Check("Class name matches the file", bool(cls and cls.group(1) == expected),
                            f"class {cls.group(1) if cls else '?'} in {test.filename}"))
        pkg = re.search(r"^\s*package\s+([\w.]+)\s*;", stripped, re.M)
        checks.append(Check("Package declaration", True, f"package {pkg.group(1)}" if pkg else
                            "No package line; COOPER QA places the test in package cooperqa"))
    if fw.language == "Python":
        local = {p.split("/")[0].removesuffix(".py") for p in getattr(project.fs, "files", [])} if project.fs else set()
        std = set(getattr(sys, "stdlib_module_names", ()))
        missing = sorted(m for m in python_imports(code) if m not in std and m not in local and m.lower() not in deps
                         and m.replace("_", "-").lower() not in deps and m not in ("pytest",))
        checks.append(Check("Imports are available", None if missing else True,
                            "Not declared in the project (check the package name): " + ", ".join(missing) if missing
                            else "Every import is standard library, part of the project or declared"))
    elif fw.language == "JavaScript":
        missing = sorted(m for m in js_imports(code) if m not in NODE_BUILTINS and m.lower() not in deps)
        checks.append(Check("Imports are declared in package.json", not missing,
                            "Missing: " + ", ".join(missing) if missing else "Every import is declared or built in"))
    risky = re.search(r"\b(rm\s+-rf|shutil\.rmtree|os\.remove|unlink|DROP\s+TABLE|TRUNCATE|DELETE\s+FROM|Runtime\.getRuntime|"
                      r"child_process|subprocess|exec\s*\(|System\.Diagnostics\.Process)\b", stripped, re.I)
    if risky:
        checks.append(Check("Safety review", None, f"Uses '{risky.group(0)}'. It will only ever run inside the isolated "
                                                   "container on a temporary copy, never on this computer."))
    test.checks = checks
    test.valid = all(c.ok is not False for c in checks)
    return checks


# ---------------------------------------------------------------------- placement and commands in the container
def place(test: CustomCodeTest, root: Path) -> tuple[Path, str]:
    """Write the test into the temporary project copy; returns (path, selector used by the run command)."""
    fw = test.fw
    if fw.language == "Java":
        code = test.code
        pkg = re.search(r"^\s*package\s+([\w.]+)\s*;", code, re.M)
        package = pkg.group(1) if pkg else "cooperqa"
        if not pkg:
            code = f"package {package};\n\n" + code
        dest = root / "src" / "test" / "java" / Path(*package.split(".")) / test.filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(code, encoding="utf-8")
        return dest, f"{package}.{test.filename[:-5]}"
    if fw.language == "C#":
        proj = next((p for p in root.rglob("*.csproj")
                     if re.search(r"xunit|nunit|mstest|Microsoft\.NET\.Test\.Sdk", p.read_text(errors="ignore"), re.I)), None)
        folder = (proj.parent if proj else root) / "CooperQa"
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / test.filename
        dest.write_text(test.code, encoding="utf-8")
        return dest, str(proj.relative_to(root)).replace("\\", "/") if proj else ""
    folder = root / ("tests/CooperQa" if fw.language == "PHP" else CUSTOM_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / test.filename
    dest.write_text(test.code, encoding="utf-8")
    return dest, str(dest.relative_to(root)).replace("\\", "/")


def command(test: CustomCodeTest, selector: str, root: Path, index: int) -> str:
    out = f"/out/custom_{index}.xml"
    name = test.framework
    if name in ("pytest", "unittest"):
        return f"python -m pytest -q -p no:cacheprovider --junitxml={out} {selector}"
    if name == "Jest":
        return f"npx --no-install jest --ci --runTestsByPath {selector} --json --outputFile=/out/jest_custom_{index}.json"
    if name == "Mocha":
        return f"npx --no-install mocha {selector} --reporter xunit --reporter-option output={out}"
    if name == "Vitest":
        return f"npx --no-install vitest run {selector} --reporter=junit --outputFile={out}"
    if name.startswith("JUnit"):
        if (root / "pom.xml").exists():
            return (f"mvn -B -o -Dmaven.repo.local=/deps test -Dtest={selector} -DfailIfNoTests=false "
                    "-Dsurefire.failIfNoSpecifiedTests=false")
        return f"gradle --no-daemon --offline -g /deps test --tests {selector}"
    if name in ("xUnit", "NUnit", "MSTest"):
        cls = test.filename.rsplit(".", 1)[0]
        return (f"dotnet test {selector} --no-restore --filter FullyQualifiedName~{cls} "
                f"--logger \"trx;LogFileName=custom_{index}.trx\" --results-directory /out")
    if name == "PHPUnit":
        return f"php vendor/bin/phpunit --log-junit {out} {selector}"
    raise ValueError(f"Unsupported framework {name}")
