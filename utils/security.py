"""Helpers that keep host secrets and untrusted archives away from each other."""
from __future__ import annotations

import os
import re
import zipfile
from pathlib import Path

# Only these host variables are passed to child processes. Everything else
# (cloud keys, tokens, database passwords in the user's shell) stays behind.
_SAFE_ENV = {
    "PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR",
    "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
    "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "LANG", "LC_ALL", "OS",
    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "DOCKER_HOST", "DOCKER_CONTEXT",
}


def sanitized_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k.upper() in _SAFE_ENV}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra:
        env.update(extra)
    return env


def mask_secret(value: str) -> str:
    value = value.strip()
    if len(value) <= 6:
        return "*" * len(value)
    return value[:3] + "*" * min(len(value) - 3, 12)


_REDACTIONS = [
    # scheme://user:password@host
    (re.compile(r"(\b[a-z][a-z0-9+.\-]*://[^:/\s@]+:)([^@/\s]+)(@)", re.I), r"\1****\3"),
    # key = "value" / key: value for secret-looking keys
    (re.compile(r"((?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key)\w*"
                r"\s*[\"']?\s*[:=]\s*[\"']?)([^\"'\s;,]{4,})", re.I), r"\1****"),
    (re.compile(r"\b(AKIA[0-9A-Z]{4})[0-9A-Z]{12}\b"), r"\1************"),
    (re.compile(r"\b(eyJ[A-Za-z0-9_\-]{6})[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]*"), r"\1****"),
    (re.compile(r"\b((?:ghp|gho|ghs|sk_live|sk_test|xox[baprs])[_\-][A-Za-z0-9]{4})[A-Za-z0-9_\-]+"), r"\1****"),
]


def redact(text: str) -> str:
    """Mask anything that looks like a credential before it is shown or exported."""
    for rx, repl in _REDACTIONS:
        text = rx.sub(repl, text)
    return text


class UnsafeArchive(Exception):
    pass


def safe_extract_zip(zip_path: Path, dest: Path, max_bytes: int = 2 * 1024 ** 3, max_files: int = 150_000) -> None:
    """Extract a ZIP without allowing path traversal, links or decompression bombs."""
    dest = dest.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        infos = zf.infolist()
        if len(infos) > max_files:
            raise UnsafeArchive(f"Archive contains too many entries ({len(infos)}).")
        if sum(i.file_size for i in infos) > max_bytes:
            raise UnsafeArchive("Archive is too large when uncompressed.")
        for info in infos:
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or ".." in name.split("/"):
                raise UnsafeArchive(f"Archive entry escapes the target directory: {info.filename}")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                continue  # skip symbolic links
            target = (dest / name).resolve()
            if dest != target and dest not in target.parents:
                raise UnsafeArchive(f"Archive entry escapes the target directory: {info.filename}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                while chunk := src.read(1024 * 256):
                    out.write(chunk)
