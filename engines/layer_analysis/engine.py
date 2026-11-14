"""F. System Layer Analyzer - inspects each layer on its own, never the overall design."""
from __future__ import annotations

import ast
import json
import posixpath
import re
import shutil
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

from core.models import LAYERS, EngineResult, Severity, Status
from core.project_scanner import file_ext
from engines.base_engine import BaseEngine, EngineContext
from engines.common import CS, JAVA, JS, PHP, PY, Rule, run_rules

# Misspellings that are never a substring of a correctly spelled English word or common identifier.
TYPOS = {
    "recieve": "receive", "reciept": "receipt", "seperat": "separat", "occured": "occurred", "occurence": "occurrence",
    "definately": "definitely", "lenght": "length", "widht": "width", "heigth": "height", "adress": "address",
    "sucess": "success", "succesful": "successful", "sucessful": "successful", "reponse": "response", "resposne": "response",
    "respone": "response", "requst": "request", "reqeust": "request", "paramter": "parameter", "paramater": "parameter",
    "arguement": "argument", "enviroment": "environment", "enviornment": "environment", "initalize": "initialize",
    "intialize": "initialize", "retreive": "retrieve", "retrive": "retrieve", "calender": "calendar", "catagory": "category",
    "cancle": "cancel", "comming": "coming", "commited": "committed", "concatinate": "concatenate", "dependan": "dependen",
    "existan": "existen", "fucntion": "function", "funciton": "function", "fuction": "function", "handeler": "handler",
    "implemention": "implementation", "independant": "independent", "langauge": "language", "libary": "library",
    "mesage": "message", "messsage": "message", "neccessary": "necessary", "necesary": "necessary", "permision": "permission",
    "priviledge": "privilege", "proccess": "process", "procces": "process", "refered": "referred", "regist ration": "registration",
    "repsitory": "repository", "repositry": "repository", "reposit ory": "repository", "serivce": "service", "servcie": "service",
    "sevice": "service", "shedule": "schedule", "succes ": "success ", "tranfer": "transfer", "transation": "transaction",
    "usuer": "user", "valdiat": "validat", "validaton": "validation", "authentiaction": "authentication",
    "authenitcat": "authenticat", "authorizaton": "authorization", "contoller": "controller", "controler": "controller",
    "conroller": "controller", "databse": "database", "datbase": "database", "passowrd": "password", "pasword": "password",
    "passsword": "password", "usernmae": "username", "udpate": "update", "updaet": "update", "delte": "delete",
    "craete": "create", "cretae": "create", "middlware": "middleware", "midleware": "middleware", "entitiy": "entity",
    "configuraton": "configuration", "confguration": "configuration", "excpetion": "exception", "exeption": "exception",
    "expection": "exception", "reponsibil": "responsibil", "avaliable": "available", "availible": "available",
    "begining": "beginning", "calcualt": "calculat", "colum ": "column ", "defualt": "default", "dafault": "default",
    "foward": "forward", "idenitf": "identif", "lable": "label", "numer ": "number ", "overriden": "overridden",
    "persistan": "persisten", "prefered": "preferred", "queyr": "query", "qurey": "query", "recrod": "record",
    "resouce": "resource", "resorce": "resource", "shoud": "should", "tempalte": "template", "thier": "their",
    "treshold": "threshold", "unkown": "unknown", "unkonwn": "unknown", "veiw": "view", "wich ": "which ",
}
TYPOS = {k: v for k, v in TYPOS.items() if " " not in k}
_TYPO_RX = re.compile("(" + "|".join(sorted(map(re.escape, TYPOS), key=len, reverse=True)) + ")", re.I)

_DB_ACCESS = (r"\b(?:SELECT\s[^\n;]{3,80}\sFROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM)\b|"
              r"\b(?:session|db|conn|connection|cursor|entityManager|em|jdbcTemplate|_context|dbContext|knex|pool|prisma)\."
              r"(?:query|execute|exec|add|commit|createQuery|createNativeQuery|persist|SaveChanges\w*|raw|\$queryRaw)\s*\(|"
              r"\bDB::(?:table|select|insert|update|delete|statement)\(|\bmongoose\.model\(")
_HTTP_OBJECTS = (r"HttpServletRequest|HttpServletResponse|\bResponseEntity\b|\breq\.(?:body|params|query|headers)\b|"
                 r"\bres\.(?:send|json|status|render|redirect)\(|\bHTTPException\b|\bJsonResponse\b|\bHttpResponse\b|"
                 r"\bIActionResult\b|\bHttpContext\b|\bflask\.request\b|\$request->|\bresponse\(\)->")

ERROR_RULES = [
    Rule("layer.empty-catch", r"catch\s*(?:\([^)]*\))?\s*\{\s*(?://[^\n]*\s*|/\*[^*]*\*/\s*)?\}", Severity.MEDIUM,
         "Empty catch block", "The error is silently discarded, hiding failures and making bugs hard to trace.",
         "Log the error and handle it, or let it propagate.", JS + JAVA + CS + PHP),
    Rule("layer.print-stack", r"catch\s*\([^)]*\)\s*\{\s*\w+\.printStackTrace\(\);\s*\}", Severity.LOW,
         "Exception is only printed", "printStackTrace writes to stderr and continues as if nothing happened.",
         "Use the application logger and decide whether to recover or rethrow.", JAVA),
    Rule("layer.catch-generic", r"catch\s*\(\s*(?:Exception|Throwable|\\?Exception|System\.Exception)\s+\$?\w+\s*\)\s*\{\s*"
         r"(?:return\s+(?:null|false|0|\"\"|''|\[\])?\s*;)\s*\}", Severity.MEDIUM, "Generic exception swallowed",
         "Catching every exception and returning a default hides real failures from callers.",
         "Catch specific exceptions and surface unexpected ones.", JAVA + CS + PHP),
    Rule("layer.promise-nocatch", r"^(?![^\n]*\.catch\()[^\n]*\.then\([^\n]*\)\s*;\s*$", Severity.LOW,
         "Promise chain without error handling", "A rejected promise here becomes an unhandled rejection.",
         "Add .catch() or use async/await inside try/catch.", JS, re.M),
]

QUALITY_RULES = [
    Rule("layer.wildcard-import", r"^from\s+[\w.]+\s+import\s+\*", Severity.LOW, "Wildcard import",
         "import * hides where names come from and can shadow existing names.", "Import the names you use explicitly.", PY, re.M),
    Rule("layer.debug-output", r"^\s*(?:console\.log|print|System\.out\.println|var_dump|dd|Console\.WriteLine)\s*\(",
         Severity.INFO, "Debug output left in code", "Ad-hoc output bypasses log levels and clutters production logs.",
         "Use the logging framework at an appropriate level.", PY + JS + JAVA + CS + PHP, re.M),
    Rule("layer.todo", r"\b(?:TODO|FIXME|HACK|XXX)\b", Severity.INFO, "Unfinished work marker",
         "TODO/FIXME markers point at known gaps.", "Resolve the note or track it in the issue tracker.",
         PY + JS + JAVA + CS + PHP, 0, True),
]


def _style(stem: str) -> str:
    if re.fullmatch(r"[a-z0-9]+", stem):
        return "lower"
    if re.fullmatch(r"[a-z0-9]+(_[a-z0-9]+)+", stem):
        return "snake_case"
    if re.fullmatch(r"[a-z0-9]+([.\-][a-z0-9]+)+", stem):
        return "kebab-case"
    if re.fullmatch(r"[A-Z][A-Za-z0-9]*", stem):
        return "PascalCase"
    if re.fullmatch(r"[a-z][A-Za-z0-9]*", stem):
        return "camelCase"
    return "mixed"


class LayerAnalysisEngine(BaseEngine):
    id = "layer_analysis"
    name = "System Layer Analyzer"
    category = "Layer Quality"
    description = "Syntax, naming, typos, missing references, circular dependencies, responsibilities and error handling per layer."

    def run(self, ctx: EngineContext, result: EngineResult) -> None:
        self.layers = ctx.project.layers
        self.sources = [f for f in ctx.adapter.source_files(ctx.fs) if ctx.fs.text(f)]
        self.file_layers: dict[str, list[str]] = defaultdict(list)
        for layer, files in self.layers.items():
            for f in files:
                self.file_layers[f].append(layer)
        steps = [
            ("syntax", self._syntax), ("naming", self._naming), ("typographical errors", self._typos),
            ("references and circular dependencies", self._references),
            ("separation of responsibilities", self._responsibilities),
            ("error handling", self._error_handling), ("code quality", self._quality),
        ]
        for i, (label, fn) in enumerate(steps):
            ctx.check()
            ctx.log(f"Layer analysis: {label}...")
            fn(ctx, result)
            ctx.progress(int(100 * (i + 1) / (len(steps) + 1)))
        result.findings += ctx.adapter_findings("layer")
        self._per_layer_verdict(result)
        result.metrics["Source files analysed"] = len(self.sources)
        for layer in LAYERS:
            result.metrics[f"{layer.capitalize()} files"] = len(self.layers.get(layer, []))
        result.limit("Layers are recognised from file and folder names; files that follow no naming convention are "
                     "analysed for syntax and quality but not attributed to a layer.")
        result.limit("Missing-reference and circular-dependency checks cover Python, JavaScript/TypeScript, Java "
                     "and PHP imports inside the project; C# namespace references are not resolved.")

    # ------------------------------------------------------------------ syntax
    def _syntax(self, ctx: EngineContext, result: EngineResult) -> None:
        errors = 0
        self.py_trees: dict[str, ast.Module] = {}
        for rel in self.sources:
            if rel.endswith(".py"):
                try:
                    self.py_trees[rel] = ast.parse(ctx.fs.text(rel), filename=rel)
                except (SyntaxError, ValueError) as exc:
                    errors += 1
                    result.add(Severity.HIGH, "Python syntax error", f"The file cannot be parsed: {getattr(exc, 'msg', exc)}.",
                               "Fix the syntax error; the module cannot be imported as it stands.",
                               rel, getattr(exc, "lineno", 0) or 0, (getattr(exc, "text", "") or "").strip(), "layer.syntax")
        for rel in ctx.fs.files:
            ext = file_ext(rel)
            name = rel.rsplit("/", 1)[-1].lower()
            text = ctx.fs.text(rel)
            if not text:
                continue
            if ext == ".json" and not re.match(r"(tsconfig|jsconfig|\.eslintrc|launch|settings|tasks|devcontainer|angular|nest-cli)",
                                               name) and "lock" not in name:
                try:
                    json.loads(text.lstrip("﻿"))
                except ValueError as exc:
                    if not re.search(r"^\s*//", text, re.M):
                        errors += 1
                        result.add(Severity.HIGH, "Invalid JSON file", f"{exc}", "Fix the JSON syntax.", rel,
                                   getattr(exc, "lineno", 0), "", "layer.syntax")
            elif ext in (".xml", ".csproj") or name == "web.config":
                try:
                    ET.fromstring(text.lstrip("﻿").encode("utf-8"))
                except ET.ParseError as exc:
                    errors += 1
                    result.add(Severity.HIGH, "Malformed XML file", f"{exc}", "Fix the XML syntax.", rel,
                               exc.position[0] if hasattr(exc, "position") else 0, "", "layer.syntax")
            elif ext in (".yml", ".yaml"):
                try:
                    import yaml
                    list(yaml.safe_load_all(text))
                except ImportError:
                    pass
                except Exception as exc:  # noqa: BLE001 - yaml raises several types
                    if "{{" not in text and "{%" not in text:
                        errors += 1
                        mark = getattr(exc, "problem_mark", None)
                        result.add(Severity.MEDIUM, "Invalid YAML file", str(getattr(exc, "problem", exc))[:200],
                                   "Fix the YAML syntax.", rel, (mark.line + 1) if mark else 0, "", "layer.syntax")
        errors += self._external_syntax(ctx, result)
        for rel in self.sources:
            if file_ext(rel) in (".java", ".cs"):
                problem = self._brackets(ctx.fs.text(rel))
                if problem:
                    errors += 1
                    result.add(Severity.MEDIUM, "Unbalanced brackets", problem,
                               "Check the file for a missing or extra bracket.", rel, 0, "", "layer.syntax")
        result.test("Syntax errors", errors == 0, f"{errors} file(s) with syntax problems")

    def _external_syntax(self, ctx: EngineContext, result: EngineResult) -> int:
        """Parser-only checks with host tools. `node --check` and `php -l` never execute the file."""
        errors = 0
        checkers = []
        if shutil.which("node"):
            checkers.append((["node", "--check"], (".js", ".cjs", ".mjs"), "JavaScript"))
        else:
            result.limit("Node.js is not installed, so JavaScript syntax was not verified.")
        if shutil.which("php"):
            checkers.append((["php", "-l"], (".php",), "PHP"))
        elif any(f.endswith(".php") for f in self.sources):
            result.limit("PHP is not installed, so PHP syntax was not verified.")
        for cmd, exts, label in checkers:
            files = [f for f in self.sources if f.endswith(exts)][:120]
            for rel in files:
                ctx.check()
                rc, out, _ = ctx.exec.run(cmd + [str(ctx.project.root / rel)], timeout=20)
                if rc != 0 and re.search(r"SyntaxError|Parse error|syntax error", out):
                    if label == "JavaScript" and re.search(r"Cannot use import statement|Unexpected token 'export'|"
                                                           r"await is only valid", out):
                        continue  # ES module parsed as CommonJS, not a real error
                    errors += 1
                    line = re.search(r":(\d+)\s*$|on line (\d+)", out, re.M)
                    msg = next((ln for ln in out.splitlines() if "rror" in ln), out[:200])
                    result.add(Severity.HIGH, f"{label} syntax error", msg.strip()[:240], "Fix the syntax error.", rel,
                               int(next(g for g in line.groups() if g)) if line else 0, "", "layer.syntax")
        return errors

    @staticmethod
    def _brackets(text: str) -> str:
        pairs = {")": "(", "]": "[", "}": "{"}
        stack: list[tuple[str, int]] = []
        i, n, line = 0, len(text), 1
        while i < n:
            c = text[i]
            if c == "\n":
                line += 1
            elif c == "/" and text[i:i + 2] == "//":
                i = text.find("\n", i)
                if i == -1:
                    break
                continue
            elif c == "/" and text[i:i + 2] == "/*":
                end = text.find("*/", i + 2)
                if end == -1:
                    return "A block comment is never closed."
                line += text.count("\n", i, end)
                i = end + 2
                continue
            elif text[i:i + 3] == '"""':
                end = text.find('"""', i + 3)
                if end == -1:
                    return ""
                line += text.count("\n", i, end)
                i = end + 3
                continue
            elif c == '"' and i > 0 and text[i - 1] == "@":  # C# verbatim string
                j = i + 1
                while j < n:
                    if text[j] == '"':
                        if text[j:j + 2] == '""':
                            j += 2
                            continue
                        break
                    j += 1
                line += text.count("\n", i, j)
                i = j + 1
                continue
            elif c in "\"'":
                j = i + 1
                while j < n and text[j] != c and text[j] != "\n":
                    j += 2 if text[j] == "\\" else 1
                i = j + 1
                continue
            elif c in "([{":
                stack.append((c, line))
            elif c in ")]}":
                if not stack or stack[-1][0] != pairs[c]:
                    return f"Unexpected '{c}' near line {line}."
                stack.pop()
            i += 1
        if stack:
            return f"'{stack[-1][0]}' opened near line {stack[-1][1]} is never closed."
        return ""

    # ------------------------------------------------------------------ naming
    def _naming(self, ctx: EngineContext, result: EngineResult) -> None:
        issues = 0
        skip = {"__init__", "index", "main", "app", "mod", "program", "startup"}
        for layer in LAYERS:
            by_ext: dict[str, list[tuple[str, str]]] = defaultdict(list)
            for rel in self.layers.get(layer, []):
                stem = rel.rsplit("/", 1)[-1].rsplit(".", 1)[0]
                if stem.lower() in skip or rel not in self.sources:
                    continue
                by_ext[file_ext(rel)].append((rel, _style(stem)))
            for ext, entries in by_ext.items():
                styles = Counter("snake_case" if s == "lower" and any(e[1] == "snake_case" for e in entries) else
                                 "kebab-case" if s == "lower" and any(e[1] == "kebab-case" for e in entries) else s
                                 for _, s in entries)
                if len(entries) < 4 or len(styles) < 2:
                    continue
                dominant, count = styles.most_common(1)[0]
                if count / len(entries) < 0.6:
                    continue
                odd = [rel for rel, s in entries if s not in (dominant, "lower")]
                if odd:
                    issues += 1
                    result.add(Severity.LOW, f"Inconsistent file naming in the {layer} layer",
                               f"Most {ext} files in this layer use {dominant}, but {len(odd)} do not.",
                               f"Rename the files to {dominant} to match the rest of the layer.",
                               odd[0], 0, ", ".join(o.rsplit('/', 1)[-1] for o in odd[:8]), "layer.naming")
        for rel in self.sources:
            if rel.endswith(".java"):
                m = re.search(r"^\s*public\s+(?:final\s+|abstract\s+)*(?:class|interface|enum|record)\s+(\w+)", ctx.fs.text(rel), re.M)
                stem = rel.rsplit("/", 1)[-1][:-5]
                if m and m.group(1) != stem:
                    issues += 1
                    result.add(Severity.HIGH, "Public type name does not match its file name",
                               f"The file declares public type '{m.group(1)}' but is named '{stem}.java'; this does not compile.",
                               "Rename the file or the type so they match.", rel, 0, "", "layer.naming")
        bad_classes, bad_funcs = [], []
        for rel, tree in self.py_trees.items():
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and not re.fullmatch(r"_?[A-Z][A-Za-z0-9]*", node.name):
                    bad_classes.append((rel, node.lineno, node.name))
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and re.search(r"[a-z][A-Z]", node.name) \
                        and not node.name.startswith(("test", "setUp", "tearDown", "assert", "visit_")):
                    bad_funcs.append((rel, node.lineno, node.name))
        for items, title, fix in ((bad_classes, "Python class names are not CapWords", "Rename classes to CapWords (PEP 8)."),
                                  (bad_funcs, "Python function names are not snake_case", "Rename functions to snake_case (PEP 8).")):
            if items:
                issues += 1
                rel, line, _ = items[0]
                result.add(Severity.LOW, title, f"{len(items)} name(s) break the convention used by the rest of the ecosystem.",
                           fix, rel, line, ", ".join(n for _, _, n in items[:10]), "layer.naming")
        result.test("Naming consistency", Status.PASSED if issues == 0 else Status.WARNING, f"{issues} naming issue(s)")

    # ------------------------------------------------------------------ typos
    def _typos(self, ctx: EngineContext, result: EngineResult) -> None:
        hits: dict[str, list[tuple[str, int]]] = defaultdict(list)
        for i, rel in enumerate(self.sources):
            if i % 50 == 0:
                ctx.check()
            text = ctx.fs.text(rel)
            for m in _TYPO_RX.finditer(text):
                hits[m.group(1).lower()].append((rel, text.count("\n", 0, m.start()) + 1))
        for wrong, places in sorted(hits.items(), key=lambda kv: -len(kv[1]))[:20]:
            rel, line = places[0]
            result.add(Severity.LOW, f"Typographical error: '{wrong}'",
                       f"'{wrong}' looks like a misspelling of '{TYPOS[wrong]}' ({len(places)} occurrence(s)). Misspelled "
                       "identifiers make code harder to search and often cause mismatched names between layers.",
                       f"Rename to '{TYPOS[wrong]}' everywhere it is used.", rel, line,
                       ", ".join(sorted({p[0].rsplit('/', 1)[-1] for p in places})[:6]), "layer.typo")
        result.test("Typographical errors", Status.PASSED if not hits else Status.WARNING,
                    f"{len(hits)} distinct misspelling(s)")

    # ------------------------------------------------------------------ references / cycles
    def _references(self, ctx: EngineContext, result: EngineResult) -> None:
        graph: dict[str, set[str]] = defaultdict(set)
        missing: list[tuple[str, int, str]] = []
        files = set(ctx.fs.files)
        py_modules: dict[str, str] = {}
        for rel in ctx.fs.with_ext(".py"):
            mod = rel[:-3].replace("/", ".")
            if mod.endswith(".__init__"):
                mod = mod[:-9]
            parts = mod.split(".")
            for start in range(len(parts)):  # allow any source root (src/, app/, ...)
                py_modules.setdefault(".".join(parts[start:]), rel)
        top_level = {m.split(".")[0] for m in py_modules}

        def resolve_py(name: str) -> str | None:
            parts = name.split(".")
            while parts:
                hit = py_modules.get(".".join(parts))
                if hit:
                    return hit
                parts = parts[:-1]
            return None

        for rel, tree in self.py_trees.items():
            pkg = rel.rsplit("/", 1)[0].replace("/", ".") if "/" in rel else ""
            nodes = list(tree.body)
            for node in tree.body:
                if isinstance(node, ast.Try):
                    nodes += node.body
            for node in nodes:
                targets: list[str] = []
                if isinstance(node, ast.Import):
                    targets = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        base = pkg.split(".") if pkg else []
                        base = base[: len(base) - (node.level - 1)] if node.level > 1 else base
                        prefix = ".".join(base + ([node.module] if node.module else []))
                        candidates = [f"{prefix}.{a.name}" if prefix else a.name for a in node.names] if not node.module else [prefix]
                        for cand in candidates:
                            hit = py_modules.get(cand) or (py_modules.get(prefix) if prefix else None)
                            folder = cand.replace(".", "/")
                            if hit:
                                graph[rel].add(hit)
                            elif not any(f.startswith(folder + "/") or f == folder + ".py" for f in files):
                                missing.append((rel, node.lineno, "." * node.level + (node.module or node.names[0].name)))
                        continue
                    base_mod = node.module or ""
                    package = py_modules.get(base_mod, "")
                    if package.endswith("__init__.py"):  # "from package import name": name may be a submodule
                        init_text = ctx.fs.text(package)
                        for alias in node.names:
                            sub = py_modules.get(f"{base_mod}.{alias.name}")
                            if sub and sub != rel:
                                graph[rel].add(sub)
                            elif not sub and alias.name != "*" and not re.search(rf"{re.escape(alias.name)}", init_text):
                                missing.append((rel, node.lineno, f"{base_mod}.{alias.name}"))
                        continue
                    targets = [base_mod]
                for name in targets:
                    hit = resolve_py(name)
                    if hit and hit != rel:
                        graph[rel].add(hit)
                    elif not hit and name.split(".")[0] in top_level and "." in name and \
                            name.split(".")[0] not in ("test", "tests") and len(py_modules) > 3:
                        root_pkg = name.split(".")[0]
                        if py_modules.get(root_pkg, "").endswith("__init__.py"):
                            missing.append((rel, node.lineno, name))

        js_rx = re.compile(r"(?:import\s+(?:[^'\"`;]*?\s+from\s+)?|export\s+[^'\"`;]*?\s+from\s+|require\(\s*|import\(\s*)"
                           r"['\"`](\.{1,2}/[^'\"`]*|\.{1,2})['\"`]")
        js_ext = ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".json", ".d.ts", "/index.ts", "/index.tsx",
                  "/index.js", "/index.jsx", "/index.mjs")
        for rel in self.sources:
            ext = file_ext(rel)
            text = ctx.fs.text(rel)
            if ext in JS:
                base = posixpath.dirname(rel)
                for m in js_rx.finditer(text):
                    spec = m.group(1)
                    if text.rfind("//", text.rfind("\n", 0, m.start()) + 1, m.start()) != -1:
                        continue
                    target = posixpath.normpath(posixpath.join(base, spec))
                    target_noext = re.sub(r"\.(js|mjs|cjs)$", "", target)  # TS/ESM writes .js for a .ts source
                    hit = next((c + e for c in (target, target_noext) for e in js_ext if c + e in files), None)
                    if hit:
                        if file_ext(hit) in JS and hit != rel:
                            graph[rel].add(hit)
                    elif not re.search(r"\.(css|scss|svg|png|jpg|graphql|html|node|wasm|vue)$", spec) and not target.startswith(".."):
                        missing.append((rel, text.count("\n", 0, m.start()) + 1, spec))
            elif ext in (".java", ".php"):
                rx = (r"^import\s+(?:static\s+)?([\w.]+)\s*;" if ext == ".java" else r"^use\s+([\w\\]+)(?:\s+as\s+\w+)?\s*;")
                for m in re.finditer(rx, text, re.M):
                    path = m.group(1).replace(".", "/").replace("\\", "/") + ext
                    hit = next((f for f in files if f.endswith("/" + path) or f.lower().endswith("/" + path.lower())), None)
                    if hit and hit != rel:
                        graph[rel].add(hit)

        for rel, line, name in missing[:15]:
            result.add(Severity.HIGH, "Import does not resolve to a file in the project",
                       f"'{name}' is imported but no matching module exists. This fails at import time.",
                       "Correct the path or name, or add the missing module.", rel, line, name, "layer.missing-ref")
        result.test("Missing references", not missing, f"{len(missing)} unresolved internal import(s)")

        cycles = self._cycles(graph)
        for cycle in cycles[:10]:
            result.add(Severity.MEDIUM, "Circular dependency",
                       f"{len(cycle)} modules import each other in a loop. Cycles cause partially initialised imports "
                       "and make the modules impossible to test or change independently.",
                       "Break the loop: extract the shared part into its own module or depend on an interface.",
                       cycle[0], 0, " -> ".join(c.rsplit("/", 1)[-1] for c in cycle[:6] + [cycle[0]]), "layer.cycle")
        result.test("Circular dependencies", Status.PASSED if not cycles else Status.WARNING,
                    f"{len(cycles)} import cycle(s) across {sum(len(c) for c in cycles)} files")
        self.graph = graph

    @staticmethod
    def _cycles(graph: dict[str, set[str]]) -> list[list[str]]:
        """Iterative Tarjan: strongly connected components with more than one member."""
        index: dict[str, int] = {}
        low: dict[str, int] = {}
        on_stack: set[str] = set()
        stack: list[str] = []
        out: list[list[str]] = []
        counter = 0
        for root in list(graph):
            if root in index:
                continue
            work = [(root, iter(sorted(graph.get(root, ()))))]
            index[root] = low[root] = counter
            counter += 1
            stack.append(root)
            on_stack.add(root)
            while work:
                node, it = work[-1]
                advanced = False
                for nxt in it:
                    if nxt not in index:
                        index[nxt] = low[nxt] = counter
                        counter += 1
                        stack.append(nxt)
                        on_stack.add(nxt)
                        work.append((nxt, iter(sorted(graph.get(nxt, ())))))
                        advanced = True
                        break
                    if nxt in on_stack:
                        low[node] = min(low[node], index[nxt])
                if advanced:
                    continue
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    comp = []
                    while True:
                        w = stack.pop()
                        on_stack.discard(w)
                        comp.append(w)
                        if w == node:
                            break
                    if len(comp) > 1:
                        out.append(sorted(comp))
        return sorted(out, key=len, reverse=True)

    # ------------------------------------------------------------------ responsibilities
    def _responsibilities(self, ctx: EngineContext, result: EngineResult) -> None:
        issues = 0
        db_rx, http_rx = re.compile(_DB_ACCESS, re.I), re.compile(_HTTP_OBJECTS)
        data_layers = [f for layer in ("repositories", "models", "entities") for f in self.layers.get(layer, [])]
        has_data_layer = bool(self.layers.get("repositories") or self.layers.get("services"))
        for rel in self.layers.get("controllers", []):
            text = ctx.fs.text(rel)
            m = db_rx.search(text)
            if m and has_data_layer and "repositories" not in self.file_layers[rel]:
                issues += 1
                if issues <= 12:
                    result.add(Severity.MEDIUM, "Controller accesses the database directly",
                               "Request handling and data access are mixed in one place, which bypasses the service / "
                               "repository layers this project already has.",
                               "Move the query into a repository or service and call that from the controller.",
                               rel, text.count("\n", 0, m.start()) + 1, m.group(0)[:120], "layer.responsibility")
            lines = text.count("\n") + 1
            if lines > 400:
                issues += 1
                result.add(Severity.LOW, "Oversized controller", f"{lines} lines: the controller likely contains business logic.",
                           "Move business rules into services and keep controllers to request/response mapping.",
                           rel, 0, "", "layer.responsibility")
        for rel in dict.fromkeys(data_layers + self.layers.get("services", [])):
            if "controllers" in self.file_layers[rel] or "middleware" in self.file_layers[rel]:
                continue
            text = ctx.fs.text(rel)
            m = http_rx.search(text)
            if m:
                issues += 1
                layer = next((x for x in ("repositories", "models", "entities", "services") if x in self.file_layers[rel]), "data")
                if issues <= 12:
                    result.add(Severity.LOW if layer == "services" else Severity.MEDIUM,
                               f"HTTP concerns inside the {layer} layer",
                               "This layer references HTTP request/response objects, tying it to the web framework.",
                               "Pass plain values in, return plain values or domain errors out, and translate to HTTP "
                               "in the controller.", rel, text.count("\n", 0, m.start()) + 1, m.group(0)[:80], "layer.responsibility")
        upward = {"models": ("controllers", "services"), "entities": ("controllers", "services", "repositories"),
                  "repositories": ("controllers",), "dtos": ("controllers", "repositories")}
        for rel, targets in getattr(self, "graph", {}).items():
            for layer, forbidden in upward.items():
                if layer in self.file_layers[rel] and not any(f in self.file_layers[rel] for f in forbidden):
                    bad = [t for t in targets if any(f in self.file_layers[t] for f in forbidden)
                           and layer not in self.file_layers[t]]
                    if bad:
                        issues += 1
                        if issues <= 12:
                            result.add(Severity.MEDIUM, f"{layer.capitalize()} layer depends on a higher layer",
                                       f"A {layer} file imports {bad[0].rsplit('/', 1)[-1]}, inverting the dependency direction.",
                                       "Lower layers must not import controllers or services; move the shared code down.",
                                       rel, 0, ", ".join(b.rsplit("/", 1)[-1] for b in bad[:4]), "layer.responsibility")
                        break
        result.test("Separation of responsibilities", Status.PASSED if issues == 0 else Status.WARNING,
                    f"{issues} responsibility issue(s)")

    # ------------------------------------------------------------------ error handling
    def _error_handling(self, ctx: EngineContext, result: EngineResult) -> None:
        before = len(result.findings)
        bare, swallowed = [], []
        for rel, tree in self.py_trees.items():
            if ctx.adapter.is_test_file(rel):
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler):
                    body_is_noop = all(isinstance(s, ast.Pass) or (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))
                                       or isinstance(s, ast.Continue) for s in node.body)
                    if node.type is None:
                        bare.append((rel, node.lineno))
                    elif body_is_noop and isinstance(node.type, ast.Name) and node.type.id in ("Exception", "BaseException"):
                        swallowed.append((rel, node.lineno))
        for items, title, desc, fix in (
            (bare, "Bare except clause", "A bare except catches SystemExit and KeyboardInterrupt and hides every error type.",
             "Catch the specific exceptions you expect."),
            (swallowed, "Exception silently swallowed", "The handler catches every exception and does nothing with it.",
             "Log the error and handle it, or let it propagate."),
        ):
            for rel, line in items[:6]:
                result.add(Severity.MEDIUM, title, desc + (f" ({len(items)} in total.)" if len(items) > 6 else ""),
                           fix, rel, line, "", "layer.error-handling")
        run_rules(ctx, result, ERROR_RULES, files=self.sources)
        handlers = sum(len(self.layers.get(layer, [])) for layer in ("controllers", "services"))
        has_global = ctx.fs.contains(r"@ControllerAdvice|@ExceptionHandler|exception_handler\(|UseExceptionHandler|"
                                     r"app\.use\(\s*(?:\(|function\s*\()\s*err\b|ExceptionFilter|@Catch\(|"
                                     r"handler\d*\s*=|errorHandler|register_error_handler|EXCEPTION_HANDLER|"
                                     r"class\s+Handler\s+extends\s+ExceptionHandler", files=self.sources)
        if handlers >= 3 and not has_global:
            result.add(Severity.LOW, "No central error handler found",
                       "No global exception handler/filter was detected, so unexpected errors probably surface as raw "
                       "framework error pages with inconsistent formats.",
                       "Register one global error handler that logs the error and returns a consistent error body.",
                       rule="layer.error-handling")
        found = len(result.findings) - before
        result.test("Error handling", Status.PASSED if found == 0 else Status.WARNING, f"{found} error-handling issue(s)")

    # ------------------------------------------------------------------ code quality
    def _quality(self, ctx: EngineContext, result: EngineResult) -> None:
        before = len([f for f in result.findings if f.severity != Severity.INFO])
        for rel in self.sources:
            lines = ctx.fs.text(rel).count("\n") + 1
            if lines > 600 and not ctx.adapter.is_test_file(rel) and "migration" not in rel.lower():
                result.add(Severity.LOW, "Very large source file", f"{lines} lines. Large files usually hold several responsibilities.",
                           "Split the file by responsibility.", rel, 0, "", "layer.quality")
        long_funcs, complex_funcs, many_args = [], [], []
        for rel, tree in self.py_trees.items():
            if ctx.adapter.is_test_file(rel):
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    length = (node.end_lineno or node.lineno) - node.lineno + 1
                    branches = sum(isinstance(n, (ast.If, ast.For, ast.While, ast.ExceptHandler, ast.BoolOp, ast.IfExp,
                                                  ast.comprehension, ast.Match if hasattr(ast, "Match") else ast.If))
                                   for n in ast.walk(node))
                    args = len(node.args.args) + len(node.args.kwonlyargs) - (1 if node.args.args and node.args.args[0].arg in ("self", "cls") else 0)
                    if length > 80:
                        long_funcs.append((rel, node.lineno, f"{node.name} ({length} lines)"))
                    if branches > 15:
                        complex_funcs.append((rel, node.lineno, f"{node.name} (complexity ~{branches + 1})"))
                    if args > 7:
                        many_args.append((rel, node.lineno, f"{node.name} ({args} parameters)"))
        for items, title, desc, fix in (
            (long_funcs, "Long functions", "Functions longer than 80 lines are hard to test and reason about.",
             "Extract coherent steps into smaller functions."),
            (complex_funcs, "Highly branched functions", "High cyclomatic complexity means many paths to test.",
             "Use early returns and split decision logic into helpers."),
            (many_args, "Functions with many parameters", "Long parameter lists are easy to call incorrectly.",
             "Group related parameters into an object."),
        ):
            if items:
                rel, line, _ = items[0]
                result.add(Severity.LOW, f"{title} ({len(items)})", desc, fix, rel, line,
                           ", ".join(i[2] for i in items[:6]), "layer.quality")
        totals = run_rules(ctx, result, QUALITY_RULES, per_rule=1, per_file=1, files=self.sources)
        result.metrics["TODO / FIXME markers"] = totals.get("layer.todo", 0)
        result.metrics["Debug output statements"] = totals.get("layer.debug-output", 0)
        found = len([f for f in result.findings if f.severity != Severity.INFO]) - before
        result.test("Code quality", Status.PASSED if found == 0 else Status.WARNING, f"{found} quality issue(s)")

    # ------------------------------------------------------------------ verdict per layer
    def _per_layer_verdict(self, result: EngineResult) -> None:
        by_file: dict[str, list] = defaultdict(list)
        for f in result.findings:
            if f.file:
                by_file[f.file].append(f)
        for layer in LAYERS:
            files = self.layers.get(layer, [])
            if not files:
                result.test(f"Layer: {layer}", Status.NOT_TESTED, "No files recognised for this layer")
                continue
            found = [f for rel in files for f in by_file.get(rel, [])]
            high = sum(f.severity in (Severity.CRITICAL, Severity.HIGH) for f in found)
            soft = sum(f.severity in (Severity.MEDIUM, Severity.LOW) for f in found)
            status = Status.FAILED if high else Status.WARNING if soft else Status.PASSED
            result.test(f"Layer: {layer}", status, f"{len(files)} file(s), {high} high and {soft} medium/low finding(s)")
