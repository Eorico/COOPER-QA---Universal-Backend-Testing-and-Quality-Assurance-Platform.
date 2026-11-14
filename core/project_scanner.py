"""Walks a project copy once and gives adapters and engines a read-only view of it."""
from __future__ import annotations

import os
import re
from collections import Counter
from pathlib import Path
from typing import Iterable, Iterator

IGNORE_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "bower_components", "venv", ".venv", "env", "virtualenv",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".idea", ".vscode", ".vs",
    "target", "obj", "dist", "build", "out", ".gradle", ".next", ".nuxt", "coverage", "htmlcov",
    "vendor", ".terraform", "site-packages", ".dart_tool",
}

TEXT_EXTS = {
    ".py", ".pyi", ".java", ".kt", ".kts", ".groovy", ".gradle", ".cs", ".csproj", ".sln", ".php",
    ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".go", ".rb", ".rs", ".scala",
    ".json", ".yml", ".yaml", ".xml", ".toml", ".ini", ".cfg", ".conf", ".config", ".properties",
    ".env", ".txt", ".md", ".sql", ".graphql", ".proto", ".html", ".sh", ".bat", ".ps1", ".lock",
    ".razor", ".cshtml", ".blade", ".prisma", ".tf",
}
TEXT_NAMES = {"dockerfile", "makefile", "pipfile", "artisan", "gemfile", "procfile", "manage.py"}
MAX_TEXT_BYTES = 1_500_000


def file_ext(rel: str) -> str:
    name = rel.rsplit("/", 1)[-1].lower()
    if name.startswith(".env"):
        return ".env"
    return os.path.splitext(name)[1]


class ProjectFiles:
    """Read-only view over a scanned project. Paths are POSIX-style and relative to the root."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.files: list[str] = []
        self.sizes: dict[str, int] = {}
        self.by_ext: Counter[str] = Counter()
        self.total_size = 0
        self.loc = 0
        self._text: dict[str, str] = {}
        self._by_name: dict[str, list[str]] = {}

    # -- lookups ---------------------------------------------------------
    def text(self, rel: str) -> str:
        if rel in self._text:
            return self._text[rel]
        content = ""
        ext = file_ext(rel)
        name = rel.rsplit("/", 1)[-1].lower()
        if (ext in TEXT_EXTS or name in TEXT_NAMES) and self.sizes.get(rel, 0) <= MAX_TEXT_BYTES:
            try:
                data = (self.root / rel).read_bytes()
                if b"\x00" not in data[:4096]:
                    content = data.decode("utf-8", errors="replace")
            except OSError:
                content = ""
        self._text[rel] = content
        return content

    def find(self, basename: str) -> list[str]:
        """All files with this exact (case-insensitive) name, shallowest first."""
        return self._by_name.get(basename.lower(), [])

    def with_ext(self, *exts: str) -> list[str]:
        wanted = set(exts)
        return [f for f in self.files if file_ext(f) in wanted]

    def matching(self, pattern: str) -> list[str]:
        rx = re.compile(pattern, re.I)
        return [f for f in self.files if rx.search(f)]

    def grep(self, pattern: "str | re.Pattern", exts: Iterable[str] | None = None,
             files: Iterable[str] | None = None, limit: int = 200) -> Iterator[tuple[str, int, str]]:
        """Yield (file, line number, line) for every match."""
        rx = re.compile(pattern) if isinstance(pattern, str) else pattern
        pool = list(files) if files is not None else (self.with_ext(*exts) if exts else self.files)
        found = 0
        for rel in pool:
            text = self.text(rel)
            if not text:
                continue
            for m in rx.finditer(text):
                line_no = text.count("\n", 0, m.start()) + 1
                start = text.rfind("\n", 0, m.start()) + 1
                end = text.find("\n", m.start())
                yield rel, line_no, text[start:end if end != -1 else len(text)]
                found += 1
                if found >= limit:
                    return

    def contains(self, pattern: str, exts: Iterable[str] | None = None, files: Iterable[str] | None = None) -> bool:
        return next(self.grep(pattern, exts, files, limit=1), None) is not None

    def forget_text(self) -> None:
        self._text.clear()


def scan_project(root: Path) -> ProjectFiles:
    fs = ProjectFiles(root)
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d.lower() not in IGNORE_DIRS
                             and not os.path.islink(os.path.join(dirpath, d)))
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            if os.path.islink(full):
                continue
            rel = os.path.relpath(full, root).replace("\\", "/")
            try:
                size = os.path.getsize(full)
            except OSError:
                continue
            fs.files.append(rel)
            fs.sizes[rel] = size
            fs.total_size += size
            fs.by_ext[file_ext(rel) or "(none)"] += 1
            fs._by_name.setdefault(name.lower(), []).append(rel)
    for paths in fs._by_name.values():
        paths.sort(key=lambda p: (p.count("/"), p))
    code_exts = {".py", ".java", ".kt", ".cs", ".php", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".go", ".rb"}
    for rel in fs.files:
        if file_ext(rel) in code_exts:
            fs.loc += fs.text(rel).count("\n") + 1 if fs.text(rel) else 0
    return fs
