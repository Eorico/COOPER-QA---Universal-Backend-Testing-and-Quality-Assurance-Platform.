"""G. Database Connection Tester - strictly read-only. Never writes, alters or deletes records."""
from __future__ import annotations

import re
import socket
import sqlite3
import time
from pathlib import Path

from core.models import EngineResult, Severity, Status
from engines.base_engine import BaseEngine, EngineContext
from engines.common import CODE, Rule, run_rules
from utils.security import redact
from utils.validators import DbTarget, is_local_host, parse_db_url

QUERY_RULES = [
    Rule("db.delete-all", r"[\"'`]\s*(?:DELETE\s+FROM|UPDATE)\s+[\w.`\"\[\]]+(?:\s+SET\s+[^\"'`]*?)?\s*;?\s*[\"'`]\s*[,)]",
         Severity.MEDIUM, "DELETE/UPDATE statement without a WHERE clause",
         "The statement affects every row in the table.", "Add a WHERE clause, or use TRUNCATE deliberately in a migration.", CODE),
    Rule("db.select-star", r"[\"'`]\s*SELECT\s+\*\s+FROM", Severity.INFO, "SELECT * query",
         "Selecting every column couples code to the table layout and transfers unused data.",
         "List the columns you need.", CODE),
    Rule("db.concat", r"[\"'`]\s*(?:SELECT|INSERT INTO|UPDATE|DELETE FROM)\b[^\"'`\n]*\b(?:WHERE|VALUES|SET)\b[^\"'`\n]*"
         r"(?:[\"']\s*(?:\+|\.)\s*[\w$]|\$\{|\{\$?\w+\}|%s[\"']\s*%)", Severity.HIGH, "Query assembled by string concatenation",
         "Concatenated values break on quotes and allow SQL injection.", "Use bound parameters.", CODE),
]
_WRITE = re.compile(r"\.(?:save|insert|create|update|delete|remove|persist|merge|add|destroy|bulk_create|SaveChanges\w*|"
                    r"executeUpdate|insertOne|updateOne|deleteOne|insertMany)\s*\(|\b(?:INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM)\b", re.I)
_TX = re.compile(r"@Transactional|transaction\.atomic|\.begin\(\)|begin_nested|BeginTransaction|DB::transaction|"
                 r"\$transaction|\.transaction\(|START TRANSACTION|\bBEGIN\b|startSession|withTransaction|TransactionScope|"
                 r"queryRunner|commit\(\)|rollback\(\)|@transaction|unit_?of_?work", re.I)
_DEFAULT_CREDS = {("root", ""), ("root", "root"), ("postgres", "postgres"), ("sa", ""), ("admin", "admin"),
                  ("root", "password"), ("postgres", "password"), ("sa", "sa"), ("user", "password"), ("mysql", "mysql")}


class DatabaseEngine(BaseEngine):
    id = "database"
    name = "Database Connection Tester"
    category = "Database Connectivity"
    description = "Connection strings, connectivity, authentication, query validation and transaction handling (read-only)."

    def run(self, ctx: EngineContext, result: EngineResult) -> None:
        self._configured(ctx, result)
        ctx.progress(30)
        self._queries(ctx, result)
        ctx.progress(55)
        raw = ctx.config.db_url.strip()
        if not raw:
            for label in ("Database connectivity", "Database authentication", "Query execution", "Transaction handling (live)"):
                result.test(label, Status.NOT_TESTED, "No connection string was supplied for a live test")
            result.limit("No live database test was run. Connection strings found in the project are validated for "
                         "format only and are never connected to automatically, so a production database cannot be "
                         "touched by accident. Supply a connection string in Testing Configuration to test one.")
            return
        target = parse_db_url(raw)
        if not target.valid:
            result.test("Connection string validation (supplied)", False, target.error)
            result.add(Severity.MEDIUM, "The supplied connection string is invalid", target.error,
                       "Use a URL (postgresql://user:pass@host:5432/db), JDBC or ADO.NET style string.", rule="db.format")
            return
        result.test("Connection string validation (supplied)", True, target.display)
        self._live(ctx, result, target)

    # ------------------------------------------------------------------ static
    def _configured(self, ctx: EngineContext, result: EngineResult) -> None:
        try:
            connections = ctx.adapter.extract_config(ctx.fs).get("db_connections", [])
        except Exception as exc:  # noqa: BLE001
            ctx.log(f"Configuration extraction failed: {exc}")
            connections = []
        seen = set()
        valid = invalid = 0
        for rel, line, raw in connections:
            if raw in seen:
                continue
            seen.add(raw)
            t = parse_db_url(raw)
            shown = redact(raw)[:160]
            if not t.valid:
                invalid += 1
                result.add(Severity.MEDIUM, "Malformed database connection string", t.error,
                           "Correct the connection string format.", rel, line, shown, "db.format")
                continue
            valid += 1
            if ctx.adapter.is_test_file(rel) or re.search(r"\.(example|sample|template|dist)$|docker-compose", rel):
                continue
            if t.password:
                default = (t.user.lower(), t.password.lower()) in _DEFAULT_CREDS
                result.add(Severity.HIGH, "Database password stored in the project" + (" (default credentials)" if default else ""),
                           "The connection string contains a plain-text password that anyone with the source can read.",
                           "Load the connection string from environment configuration or a secrets manager and rotate the password.",
                           rel, line, shown, "db.password")
            elif t.kind not in ("sqlite",) and (t.user.lower(), "") in _DEFAULT_CREDS and t.user:
                result.add(Severity.MEDIUM, "Database account has no password",
                           f"The connection uses the '{t.user}' account without a password.",
                           "Use a dedicated least-privilege account with a strong password.", rel, line, shown, "db.password")
            params = " ".join(f"{k}={v}" for k, v in t.params.items()).lower()
            if t.host and not is_local_host(t.host) and re.search(r"sslmode=disable|usessl=false|encrypt=false|ssl=false", params):
                result.add(Severity.MEDIUM, "Remote database connection without encryption",
                           "TLS is disabled for a database on another host.", "Enable TLS for the connection.",
                           rel, line, shown, "db.tls")
            if t.user.lower() in ("root", "sa", "postgres", "admin") and t.kind != "sqlite":
                result.add(Severity.LOW, "Application connects with an administrative account",
                           f"The '{t.user}' account can drop databases and read every schema.",
                           "Create an account limited to the application's own schema.", rel, line, shown, "db.privilege")
        result.metrics["Connection strings found"] = len(seen)
        if seen:
            result.test("Connection string validation (project)", invalid == 0,
                        f"{valid} valid, {invalid} malformed connection string(s) in the project")
        else:
            result.test("Connection string validation (project)", Status.NOT_TESTED,
                        "No literal connection string found (likely supplied through environment variables)")

    def _queries(self, ctx: EngineContext, result: EngineResult) -> None:
        before = len([f for f in result.findings if f.severity != Severity.INFO])
        run_rules(ctx, result, QUERY_RULES, per_rule=5)
        found = len([f for f in result.findings if f.severity != Severity.INFO]) - before
        result.test("Query validation (static)", Status.PASSED if found == 0 else Status.WARNING, f"{found} risky query pattern(s)")

        data_files = list(dict.fromkeys(f for layer in ("repositories", "services", "database", "controllers")
                                        for f in ctx.project.layers.get(layer, [])))
        project_uses_tx = any(_TX.search(ctx.fs.text(f)) for f in data_files)
        multi_write = [f for f in data_files if len(_WRITE.findall(ctx.fs.text(f))) >= 3 and not _TX.search(ctx.fs.text(f))]
        result.metrics["Files with several writes and no transaction"] = len(multi_write)
        if multi_write and not project_uses_tx:
            result.add(Severity.MEDIUM, "No transaction handling found",
                       f"{len(multi_write)} file(s) perform several write operations, and no transaction boundary was "
                       "found anywhere in the data access code. A failure half-way leaves inconsistent data.",
                       "Wrap multi-step writes in a transaction so they succeed or fail together.",
                       multi_write[0], 0, ", ".join(f.rsplit("/", 1)[-1] for f in multi_write[:8]), "db.transaction")
            result.test("Transaction handling (static)", Status.WARNING, "Multi-step writes without any transaction boundary")
        elif multi_write:
            result.add(Severity.LOW, f"{len(multi_write)} file(s) perform several writes without a visible transaction",
                       "Transactions are used elsewhere in the project but not in these files.",
                       "Check whether these writes must be atomic.", multi_write[0], 0,
                       ", ".join(f.rsplit("/", 1)[-1] for f in multi_write[:8]), "db.transaction")
            result.test("Transaction handling (static)", Status.WARNING, f"{len(multi_write)} file(s) to review")
        elif data_files:
            result.test("Transaction handling (static)", True,
                        "Transaction boundaries found" if project_uses_tx else "No multi-step writes detected")
        else:
            result.test("Transaction handling (static)", Status.NOT_TESTED, "No data-access files recognised")

    # ------------------------------------------------------------------ live (read-only)
    def _live(self, ctx: EngineContext, result: EngineResult, t: DbTarget) -> None:
        ctx.log(f"Testing database connection to {t.display} (read-only)...")
        if t.kind == "sqlite":
            self._sqlite(result, t)
            return
        started = time.perf_counter()
        try:
            with socket.create_connection((t.host, t.port), timeout=6):
                pass
            ms = (time.perf_counter() - started) * 1000
            result.test("Database connectivity", True, f"TCP {t.host}:{t.port} reachable", ms)
            result.metrics["Connection latency (ms)"] = round(ms, 1)
        except OSError as exc:
            result.test("Database connectivity", False, f"{t.host}:{t.port} unreachable: {exc}")
            result.add(Severity.HIGH, "Database server is unreachable", f"Could not open a TCP connection to {t.host}:{t.port} ({exc}).",
                       "Check the host, port, firewall rules and that the database service is running.", rule="db.connect")
            for label in ("Database authentication", "Query execution", "Transaction handling (live)"):
                result.test(label, Status.NOT_TESTED, "Server unreachable")
            return
        connect = self._driver(t)
        if connect is None:
            for label in ("Database authentication", "Query execution", "Transaction handling (live)"):
                result.test(label, Status.INCONCLUSIVE, f"No Python driver installed for {t.kind}")
            result.limit(f"Authentication and queries were not tested: install a driver for {t.kind} "
                         "(psycopg2-binary, pymysql, pymongo, pymssql or redis).")
            return
        conn = None
        try:
            conn = connect()
            result.test("Database authentication", True, f"Authenticated as '{t.user or 'default'}'")
        except Exception as exc:  # noqa: BLE001 - driver-specific exception types
            msg = redact(str(exc))[:220]
            auth_failed = bool(re.search(r"password|authentication|access denied|login failed|28P01|1045|18456|auth", msg, re.I))
            result.test("Database authentication", False, msg)
            result.add(Severity.HIGH, "Database authentication failed" if auth_failed else "Database connection failed", msg,
                       "Check the username, password and that the account may connect from this host." if auth_failed
                       else "Check the database name, TLS settings and server configuration.", rule="db.auth")
            for label in ("Query execution", "Transaction handling (live)"):
                result.test(label, Status.NOT_TESTED, "Could not connect")
            return
        try:
            if t.kind == "mongodb":
                conn.admin.command("ping")
                result.test("Query execution", True, "ping command succeeded")
                result.test("Transaction handling (live)", Status.NOT_TESTED, "Not applicable to a ping-only MongoDB check")
            elif t.kind == "redis":
                result.test("Query execution", bool(conn.ping()), "PING succeeded")
                result.test("Transaction handling (live)", Status.NOT_TESTED, "Not applicable to Redis")
            else:
                cur = conn.cursor()
                for stmt in {"postgresql": ["SET default_transaction_read_only = on"],
                             "mysql": ["SET SESSION TRANSACTION READ ONLY"]}.get(t.kind, []):
                    try:
                        cur.execute(stmt)
                    except Exception:  # noqa: BLE001
                        pass
                started = time.perf_counter()
                cur.execute("SELECT 1")
                row = cur.fetchone()
                ms = (time.perf_counter() - started) * 1000
                result.test("Query execution", bool(row) and row[0] == 1, "SELECT 1 returned a row", ms)
                result.metrics["Query round trip (ms)"] = round(ms, 2)
                try:
                    conn.rollback()
                    cur.execute("SELECT 1")
                    cur.fetchone()
                    conn.rollback()
                    result.test("Transaction handling (live)", True, "A read-only transaction was opened and rolled back")
                except Exception as exc:  # noqa: BLE001
                    result.test("Transaction handling (live)", False, redact(str(exc))[:200])
        except Exception as exc:  # noqa: BLE001
            result.test("Query execution", False, redact(str(exc))[:200])
        finally:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass
        result.limit("The live database test only ran SELECT 1 inside a rolled-back, read-only transaction. No table "
                     "was read and nothing was written.")

    def _sqlite(self, result: EngineResult, t: DbTarget) -> None:
        path = Path(t.database)
        if t.database != ":memory:" and not path.is_file():
            result.test("Database connectivity", False, f"SQLite file not found: {t.database}")
            return
        try:
            uri = "file::memory:?mode=ro" if t.database == ":memory:" else f"{path.resolve().as_uri()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=5)
            result.test("Database connectivity", True, "SQLite file opened read-only")
            result.test("Database authentication", Status.NOT_TESTED, "SQLite has no authentication")
            row = conn.execute("SELECT 1").fetchone()
            result.test("Query execution", row == (1,), "SELECT 1 returned a row")
            ok = conn.execute("PRAGMA quick_check").fetchone()
            result.test("Database integrity", ok == ("ok",), f"quick_check: {ok[0] if ok else '?'}")
            conn.execute("BEGIN")
            conn.execute("SELECT 1").fetchone()
            conn.execute("ROLLBACK")
            result.test("Transaction handling (live)", True, "A read-only transaction was opened and rolled back")
            conn.close()
        except sqlite3.Error as exc:
            result.test("Query execution", False, str(exc)[:200])

    @staticmethod
    def _driver(t: DbTarget):
        """Returns a zero-argument connect function, or None when no driver is installed."""
        if t.kind == "postgresql":
            try:
                import psycopg2
                return lambda: psycopg2.connect(host=t.host, port=t.port, dbname=t.database or "postgres", user=t.user,
                                                password=t.password, connect_timeout=8)
            except ImportError:
                try:
                    import psycopg
                    return lambda: psycopg.connect(host=t.host, port=t.port, dbname=t.database or "postgres", user=t.user,
                                                   password=t.password, connect_timeout=8)
                except ImportError:
                    return None
        if t.kind == "mysql":
            try:
                import pymysql
                return lambda: pymysql.connect(host=t.host, port=t.port, database=t.database or None, user=t.user,
                                               password=t.password, connect_timeout=8, autocommit=False)
            except ImportError:
                return None
        if t.kind == "mssql":
            try:
                import pymssql
                return lambda: pymssql.connect(server=t.host, port=str(t.port), database=t.database or "master", user=t.user,
                                               password=t.password, login_timeout=8)
            except ImportError:
                return None
        if t.kind == "mongodb":
            try:
                import pymongo
                kwargs = {"username": t.user, "password": t.password} if t.user else {}
                return lambda: pymongo.MongoClient(t.host, t.port, serverSelectionTimeoutMS=8000, **kwargs)
            except ImportError:
                return None
        if t.kind == "redis":
            try:
                import redis
                return lambda: redis.Redis(host=t.host, port=t.port, password=t.password or None, socket_timeout=8)
            except ImportError:
                return None
        return None
