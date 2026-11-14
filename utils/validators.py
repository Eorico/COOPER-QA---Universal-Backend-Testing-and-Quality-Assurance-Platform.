"""Input validation for everything the user hands to the application."""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit


def validate_project_dir(path: str) -> tuple[bool, str]:
    p = Path(path)
    if not path or not p.is_dir():
        return False, "The selected path is not a directory."
    try:
        next(p.iterdir())
    except StopIteration:
        return False, "The selected directory is empty."
    except OSError as exc:
        return False, f"The directory cannot be read: {exc}"
    return True, ""


def validate_zip(path: str) -> tuple[bool, str]:
    p = Path(path)
    if not p.is_file():
        return False, "The selected file does not exist."
    if not zipfile.is_zipfile(p):
        return False, "The selected file is not a valid ZIP archive."
    return True, ""


def validate_git_source(source: str) -> tuple[bool, str]:
    source = source.strip()
    if not source:
        return False, "Enter a repository URL or a local repository path."
    if source.startswith("-"):
        return False, "Invalid repository location."
    if re.match(r"^(https://|ssh://|git@[\w.\-]+:)", source):
        return True, ""
    if Path(source).is_dir():
        return True, ""
    return False, "Use an https:// or ssh URL, or the path of a local repository."


def validate_url(url: str) -> tuple[bool, str]:
    url = url.strip()
    if not url:
        return False, "No URL provided."
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False, "The target must be an http:// or https:// URL."
    return True, ""


def is_local_host(host: str) -> bool:
    host = (host or "").lower()
    return host in ("localhost", "127.0.0.1", "::1", "0.0.0.0", "host.docker.internal") or host.endswith(".localhost")


DEFAULT_PORTS = {"postgresql": 5432, "mysql": 3306, "mssql": 1433, "mongodb": 27017, "redis": 6379, "oracle": 1521}

_SCHEME_KIND = {
    "postgres": "postgresql", "postgresql": "postgresql", "pgsql": "postgresql",
    "mysql": "mysql", "mariadb": "mysql",
    "mssql": "mssql", "sqlserver": "mssql",
    "mongodb": "mongodb", "mongodb+srv": "mongodb",
    "redis": "redis", "rediss": "redis",
    "sqlite": "sqlite", "oracle": "oracle",
}


@dataclass
class DbTarget:
    kind: str = ""
    host: str = ""
    port: int = 0
    database: str = ""
    user: str = ""
    password: str = ""
    params: dict[str, str] = field(default_factory=dict)
    valid: bool = False
    error: str = ""

    @property
    def display(self) -> str:
        if self.kind == "sqlite":
            return f"sqlite: {self.database}"
        return f"{self.kind}://{self.user + '@' if self.user else ''}{self.host}:{self.port}/{self.database}"


def parse_db_url(raw: str) -> DbTarget:
    """Understand URL, JDBC and ADO.NET style connection strings."""
    raw = raw.strip().strip("\"'")
    t = DbTarget()
    if not raw:
        t.error = "Empty connection string."
        return t
    if raw.lower().startswith("jdbc:"):
        raw = raw[5:]
        # jdbc:sqlserver://host:1433;databaseName=x;user=y;password=z
        if raw.lower().startswith("sqlserver://") and ";" in raw:
            head, *pairs = raw.split(";")
            parts = urlsplit(head)
            t.kind, t.host, t.port = "mssql", parts.hostname or "", parts.port or 1433
            for pair in pairs:
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    t.params[k.strip().lower()] = v.strip()
            t.database = t.params.get("databasename", t.params.get("database", ""))
            t.user = t.params.get("user", t.params.get("username", ""))
            t.password = t.params.get("password", "")
            t.valid = bool(t.host)
            return t
    if "://" in raw:
        parts = urlsplit(raw)
        scheme = parts.scheme.lower().split("+")[0] if not parts.scheme.lower().startswith("mongodb") else parts.scheme.lower()
        t.kind = _SCHEME_KIND.get(scheme, "")
        if not t.kind:
            t.error = f"Unsupported database scheme '{parts.scheme}'."
            return t
        t.params = {k.lower(): v[0] for k, v in parse_qs(parts.query).items()}
        if t.kind == "sqlite":
            t.database = unquote(raw.split("://", 1)[1].split("?")[0]).lstrip("/") if not re.match(
                r"^sqlite:////", raw) else "/" + unquote(raw.split(":////", 1)[1].split("?")[0])
            t.valid = bool(t.database)
            if not t.valid:
                t.error = "SQLite connection string has no file path."
            return t
        try:
            t.host = parts.hostname or ""
            t.port = parts.port or DEFAULT_PORTS.get(t.kind, 0)
        except ValueError:
            t.error = "The port in the connection string is not a number."
            return t
        t.user = unquote(parts.username or t.params.get("user", ""))
        t.password = unquote(parts.password or t.params.get("password", ""))
        t.database = unquote(parts.path.lstrip("/"))
        if not t.host:
            t.error = "The connection string has no host."
            return t
        t.valid = True
        return t
    if "=" in raw and ";" in raw or re.match(r"^\s*(server|data source|host)\s*=", raw, re.I):
        for pair in raw.split(";"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                t.params[k.strip().lower()] = v.strip()
        p = t.params
        server = p.get("server") or p.get("data source") or p.get("host") or p.get("addr") or ""
        if p.get("data source", "").lower().endswith((".db", ".sqlite", ".sqlite3")):
            t.kind, t.database, t.valid = "sqlite", p["data source"], True
            return t
        server = re.sub(r"^tcp:", "", server, flags=re.I)
        port = p.get("port", "")
        if "," in server:
            server, port = server.split(",", 1)
        elif server.count(":") == 1:
            server, port = server.split(":", 1)
        t.host = server.split("\\")[0].strip()
        if t.host in (".", "(local)", "(localdb)"):
            t.host = "localhost"
        t.database = p.get("database") or p.get("initial catalog") or ""
        t.user = p.get("user id") or p.get("uid") or p.get("username") or p.get("user") or ""
        t.password = p.get("password") or p.get("pwd") or ""
        if "port" in p and ("username" in p or "host" in p):
            t.kind = "postgresql" if port.strip() in ("5432", "") else "mysql"
        elif "uid" in p and port.strip() == "3306":
            t.kind = "mysql"
        else:
            t.kind = "mssql"
        try:
            t.port = int(port) if str(port).strip() else DEFAULT_PORTS[t.kind]
        except ValueError:
            t.error = "The port in the connection string is not a number."
            return t
        if not t.host:
            t.error = "The connection string has no server/host."
            return t
        t.valid = True
        return t
    t.error = "Unrecognised connection string format."
    return t
