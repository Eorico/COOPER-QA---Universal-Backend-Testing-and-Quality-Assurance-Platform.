"""Data Consistency Tester - does an API operation produce the expected database change?

For each REST resource: create a record through the API, then look it up in the database (read-only SELECT);
update it and check the new value is stored; delete it and check the row is gone (or soft-deleted). It also
scans foreign keys for orphaned rows (child rows pointing at parents that no longer exist).

The database session is read-only; every change is made through the API, on records COOPER QA created, and
those records are deleted again at the end. SQL databases only (PostgreSQL, MySQL/MariaDB, SQL Server, SQLite).
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Optional

from core.models import EngineResult, Severity, Status
from engines.base_engine import BaseEngine, EngineContext
from engines.common import all_endpoints, get_auth, require_target
from engines.crud_support import (Ledger, build_payload, extract_id, fallback_payload, find_resources, norm_key,
                                  run_marker, schema_for, send_json, show, update_payload, writes_allowed)
from engines.database.engine import DatabaseEngine
from utils.security import redact
from utils.validators import parse_db_url

SAFE_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*$")


class Db:
    """Minimal read-only SQL access across drivers."""

    def __init__(self, target) -> None:
        self.t = target
        self.kind = target.kind
        if self.kind == "sqlite":
            path = Path(target.database)
            self.conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
        else:
            connect = DatabaseEngine._driver(target)
            if connect is None:
                raise RuntimeError(f"No Python driver is installed for {self.kind}.")
            self.conn = connect()
            cur = self.conn.cursor()
            for stmt in {"postgresql": ["SET default_transaction_read_only = on"],
                         "mysql": ["SET SESSION TRANSACTION READ ONLY"]}.get(self.kind, []):
                try:
                    cur.execute(stmt)
                except Exception:  # noqa: BLE001
                    pass
        self.ph = "?" if self.kind == "sqlite" else "%s"

    def q(self, name: str) -> str:
        if not SAFE_IDENT.match(name):
            raise ValueError(f"unsafe identifier {name!r}")
        return {"mysql": f"`{name}`", "mssql": f"[{name}]"}.get(self.kind, f'"{name}"')

    def rows(self, sql: str, params: tuple = ()) -> list[tuple]:
        cur = self.conn.cursor()
        cur.execute(sql, params)
        out = cur.fetchall()
        if self.kind != "sqlite":
            self.conn.rollback()   # never keep a transaction open
        return out

    def fresh(self) -> None:
        """New snapshot so rows written by the API since the last query are visible."""
        try:
            self.conn.rollback()
        except Exception:  # noqa: BLE001
            pass

    def tables(self) -> list[str]:
        if self.kind == "sqlite":
            return [r[0] for r in self.rows("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        if self.kind == "postgresql":
            sql = ("SELECT table_name FROM information_schema.tables WHERE table_type='BASE TABLE' "
                   "AND table_schema NOT IN ('pg_catalog','information_schema')")
        elif self.kind == "mysql":
            sql = "SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE() AND table_type='BASE TABLE'"
        else:
            sql = "SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE='BASE TABLE'"
        return [r[0] for r in self.rows(sql)]

    def columns(self, table: str) -> list[str]:
        if self.kind == "sqlite":
            return [r[1] for r in self.rows(f"PRAGMA table_info({self.q(table)})")]
        return [r[0] for r in self.rows("SELECT column_name FROM information_schema.columns WHERE table_name = "
                                        + self.ph, (table,))]

    def find(self, table: str, column: str, value: str) -> Optional[dict]:
        cols = self.columns(table)
        rows = self.rows(f"SELECT * FROM {self.q(table)} WHERE {self.q(column)} = {self.ph}", (value,))
        return dict(zip(cols, rows[0])) if rows else None

    def foreign_keys(self) -> list[tuple[str, str, str, str]]:
        """(child table, child column, parent table, parent column)."""
        if self.kind == "sqlite":
            out = []
            for t in self.tables():
                for r in self.rows(f"PRAGMA foreign_key_list({self.q(t)})"):
                    out.append((t, r[3], r[2], r[4] or "id"))
            return out
        if self.kind in ("postgresql", "mssql"):
            sql = ("SELECT kcu.table_name, kcu.column_name, ccu.table_name, ccu.column_name "
                   "FROM information_schema.table_constraints tc "
                   "JOIN information_schema.key_column_usage kcu ON tc.constraint_name = kcu.constraint_name "
                   "JOIN information_schema.constraint_column_usage ccu ON ccu.constraint_name = tc.constraint_name "
                   "WHERE tc.constraint_type = 'FOREIGN KEY'")
        else:
            sql = ("SELECT table_name, column_name, referenced_table_name, referenced_column_name FROM "
                   "information_schema.key_column_usage WHERE table_schema = DATABASE() AND referenced_table_name IS NOT NULL")
        return [tuple(r) for r in self.rows(sql)]

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:  # noqa: BLE001
            pass


def match_table(tables: list[str], name: str) -> Optional[str]:
    base = norm_key(name)
    singular = base[:-3] + "y" if base.endswith("ies") else base[:-2] if base.endswith("ses") else base.rstrip("s")
    wanted = {base, singular, singular + "s", singular + "es", "tbl" + singular, singular + "table"}
    for t in tables:
        if norm_key(t) in wanted:
            return t
    for t in tables:
        if norm_key(t).endswith(singular):
            return t
    return None


class ConsistencyEngine(BaseEngine):
    id = "consistency"
    name = "Data Consistency Tester"
    category = "Data Consistency"
    description = ("Checks that API operations produce the expected database changes, relationships and deletions "
                   "(read-only database session; test environments only).")
    needs_target = True

    def run(self, ctx: EngineContext, result: EngineResult) -> None:
        if not writes_allowed(ctx, result, "Data consistency testing"):
            return
        raw = ctx.config.db_url.strip()
        if not raw:
            result.not_tested("Data consistency testing compares API results with the database, so it needs the "
                              "test database connection string in Testing Configuration.")
            return
        dbt = parse_db_url(raw)
        if not dbt.valid or dbt.kind in ("mongodb", "redis"):
            result.not_tested("A SQL connection string (PostgreSQL, MySQL, SQL Server or SQLite) is needed for "
                              "data consistency checks." + (f" {dbt.error}" if not dbt.valid else ""))
            return
        target = require_target(ctx, result, "data consistency testing")
        if not target:
            return
        try:
            db = Db(dbt)
        except Exception as exc:  # noqa: BLE001 - driver-specific
            result.inconclusive(f"Could not open a read-only database session: {redact(str(exc))[:200]}")
            return
        try:
            tables = db.tables()
            result.metrics["Tables found"] = len(tables)
            self._relationships(ctx, result, db)
            ctx.progress(30)
            resources = find_resources(all_endpoints(ctx))
            if not resources:
                result.test("API changes reach the database", Status.NOT_TESTED, "No create/read resource was discovered")
                return
            auth = get_auth(ctx)
            ledger = Ledger(target, auth.headers, auth.cookies)
            try:
                tested = 0
                for res in resources[:4]:
                    table = match_table(tables, res.name)
                    if not table:
                        result.test(f"[{res.name}] Table found for resource", Status.WARNING,
                                    f"No table name matches '{res.name}' ({len(tables)} tables)")
                        continue
                    tested += 1
                    self._roundtrip(ctx, result, target, db, res, table, auth, ledger)
                    ctx.progress(30 + 15 * tested)
            finally:
                ledger.cleanup(result)
            result.limit("Tables are matched to API resources by name; resources whose table has a different name "
                         "were skipped.")
        except Exception as exc:  # noqa: BLE001
            result.test("Database queries", Status.INCONCLUSIVE, redact(str(exc))[:200])
        finally:
            db.close()
        result.limit("The database session is read-only: every change was made through the API, and only SELECT "
                     "queries ran against the database.")

    def _relationships(self, ctx, result: EngineResult, db: Db) -> None:
        try:
            fks = db.foreign_keys()
        except Exception as exc:  # noqa: BLE001
            result.test("Relationship integrity (foreign keys)", Status.INCONCLUSIVE, redact(str(exc))[:160])
            return
        result.metrics["Foreign keys"] = len(fks)
        if not fks:
            result.test("Relationship integrity (foreign keys)", Status.WARNING,
                        "No foreign keys are declared, so the database does not enforce relationships")
            return
        orphans = []
        for child, col, parent, pcol in fks[:40]:
            ctx.check()
            try:
                sql = (f"SELECT COUNT(*) FROM {db.q(child)} c LEFT JOIN {db.q(parent)} p ON c.{db.q(col)} = p.{db.q(pcol)} "
                       f"WHERE c.{db.q(col)} IS NOT NULL AND p.{db.q(pcol)} IS NULL")
                n = db.rows(sql)[0][0]
            except Exception:  # noqa: BLE001 - unusual schemas; skip the pair
                continue
            if n:
                orphans.append(f"{child}.{col} -> {parent}.{pcol}: {n}")
        result.test("Relationship integrity (foreign keys)", not orphans,
                    f"{len(fks)} foreign key(s) checked" + (f"; orphaned rows: {'; '.join(orphans[:5])}" if orphans else ", no orphans"))
        if orphans:
            result.add(Severity.MEDIUM, f"{len(orphans)} relationship(s) have orphaned rows",
                       "Child rows reference parent rows that no longer exist: " + "; ".join(orphans[:6]),
                       "Enforce foreign keys (ON DELETE CASCADE / RESTRICT) and clean the orphaned rows.", rule="consistency.orphans")

    def _roundtrip(self, ctx, result, target, db: Db, res, table: str, auth, ledger: Ledger) -> None:
        marker = run_marker()
        create = res.ops["create"]
        doc, schema = schema_for(ctx, "POST", create.path)
        payload = build_payload(doc, schema, marker) if schema else fallback_payload(res.name, marker)
        resp = send_json(target, "POST", create.path, payload, auth.headers, auth.cookies)
        rid = extract_id(resp, res.name) if resp is not None and resp.status_code in (200, 201) else None
        record = ledger.add(res, rid, payload)
        endpoint = f"POST {create.path}"
        if not record:
            result.test(f"[{res.name}] Created record is stored", Status.INCONCLUSIVE, f"{endpoint} -> {show(resp)}")
            return
        cols = db.columns(table)
        pk = next((c for c in cols if c.lower() in ("id", "_id", "uuid", norm_key(res.name).rstrip("s") + "id")), cols[0] if cols else "id")
        db.fresh()
        row = db.find(table, pk, record.rid)
        diffs = []
        if row:
            index = {norm_key(k): v for k, v in row.items()}
            for k, v in payload.items():
                stored = index.get(norm_key(k))
                if stored is not None and not isinstance(v, (dict, list)) and "password" not in k.lower() \
                        and str(stored).strip().lower() != str(v).strip().lower():
                    diffs.append(f"{k}: sent {v!r}, stored {stored!r}")
        result.test(f"[{res.name}] Created record is stored in '{table}'", bool(row) and not diffs,
                    (f"row {pk}={record.rid} found" if row else f"no row with {pk}={record.rid}")
                    + (f"; differences: {'; '.join(diffs[:3])}" if diffs else ""),
                    endpoint=endpoint, assertion="a row exists with the returned id and the sent values",
                    expected="row present", actual="row present" if row else "row missing")
        if not row:
            result.add(Severity.HIGH, f"{res.name}: API reports success but no database row was written",
                       f"{endpoint} returned id {record.rid}, but {table}.{pk} has no such row.",
                       "Check transactions are committed and the API writes to the expected database.", rule="consistency.create")
        if diffs:
            result.add(Severity.MEDIUM, f"{res.name}: stored values differ from the request",
                       "; ".join(diffs[:5]), "Check field mapping and conversions between the API and the database.",
                       rule="consistency.values")

        op = "PUT" if "update" in res.ops else "PATCH" if "patch" in res.ops else ""
        path = res.item_path(record.rid)
        if op and row:
            body, key = update_payload(payload, marker)
            if key:
                upd = send_json(target, op, path, body if op == "PUT" else {key: body[key]}, auth.headers, auth.cookies)
                db.fresh()
                after = db.find(table, pk, record.rid) or {}
                stored = {norm_key(k): v for k, v in after.items()}.get(norm_key(key))
                ok = upd is not None and upd.status_code < 300 and str(stored) == str(body[key])
                result.test(f"[{res.name}] Update is written to the database", ok,
                            f"{op} {path} -> {show(upd)}; {table}.{key} = {stored!r}",
                            endpoint=f"{op} {path}", assertion=f"{table}.{key} holds the new value",
                            expected=str(body[key]), actual=str(stored))
        if "delete" in res.ops and row:
            dele = target.request("DELETE", path, headers=auth.headers, cookies=auth.cookies)
            if dele is not None and dele.status_code < 300:
                record.deleted = True
            db.fresh()
            after = db.find(table, pk, record.rid)
            soft = bool(after) and any(k.lower() in ("deleted_at", "deletedat", "is_deleted", "isdeleted", "deleted")
                                       and v not in (None, 0, False, "0") for k, v in (after or {}).items())
            status = Status.PASSED if not after else Status.WARNING if soft else Status.FAILED
            result.test(f"[{res.name}] Delete removes the row", status,
                        f"DELETE {path} -> {show(dele)}; " + ("row removed" if not after else
                                                              "row kept as soft-deleted" if soft else "row still present"),
                        endpoint=f"DELETE {path}", assertion="row is removed (or flagged as deleted)",
                        expected="no row", actual="row present" if after else "no row")
            if after and not soft:
                result.add(Severity.HIGH, f"{res.name}: deleted through the API but still in the database",
                           f"DELETE {path} succeeded, but {table} still holds the row and it is not flagged as deleted.",
                           "Check the delete handler commits its transaction and targets the right table.",
                           rule="consistency.delete")
