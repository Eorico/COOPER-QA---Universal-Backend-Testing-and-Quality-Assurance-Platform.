"""Business Workflow Tester - runs a whole user journey end to end.

Register -> Login -> (Profile) -> Create record -> Read -> Update -> Delete -> Logout, each step using the
output of the previous one (token, record id). A failing step stops the journey and later steps are reported
as blocked, with a diagnosis of the failing step. Your own multi-step workflows can be built in the API Client
(chained requests with extracted variables) and added to the assessment as custom tests.
"""
from __future__ import annotations

import re

from core.models import EngineResult, Severity, Status
from engines.base_engine import BaseEngine, EngineContext
from engines.common import all_endpoints, extract_token, require_target, short, try_login
from engines.crud_support import (Ledger, build_payload, ctx_of, extract_id, fallback_payload, find_resources,
                                  mismatches, run_marker, schema_for, send_json, show, unwrap, update_payload,
                                  writes_allowed)

REGISTER = re.compile(r"(register|sign-?up|signup|users/?$|accounts/?$)", re.I)
LOGIN = re.compile(r"(log-?in|sign-?in|token|auth/?$|session)", re.I)
LOGOUT = re.compile(r"(log-?out|sign-?out)", re.I)
PROFILE = re.compile(r"(/me$|/profile$|/users/me$|/account$|/whoami$)", re.I)


class WorkflowEngine(BaseEngine):
    id = "workflow"
    name = "Business Workflow Tester"
    category = "Business Workflows"
    description = ("Tests complete journeys such as Register, Login, Create, Update and Delete record, passing "
                   "tokens and ids from step to step (test environments only).")
    needs_target = True

    def run(self, ctx: EngineContext, result: EngineResult) -> None:
        if not writes_allowed(ctx, result, "Workflow testing"):
            return
        target = require_target(ctx, result, "workflow testing")
        if not target:
            return
        endpoints = all_endpoints(ctx)
        marker = run_marker()
        steps: list[str] = []
        blocked = ""

        def step(name: str, ok, detail: str, **context) -> bool:
            nonlocal blocked
            if blocked:
                result.test(f"Step {len(steps) + 1}: {name}", Status.NOT_TESTED, f"Blocked: '{blocked}' failed earlier")
                steps.append(name)
                return False
            status = ok if isinstance(ok, Status) else (Status.PASSED if ok else Status.FAILED)
            result.test(f"Step {len(steps) + 1}: {name}", status, detail, **context)
            steps.append(name)
            if status == Status.FAILED:
                blocked = name
            return status in (Status.PASSED, Status.WARNING)

        cfg = ctx.config
        username, password, headers, cookies = cfg.auth_username, cfg.auth_password, {}, None
        register = next((e for e in endpoints if e.method == "POST" and REGISTER.search(e.path) and e.protected is not True), None)
        if register:
            doc, schema = schema_for(ctx, "POST", register.path)
            body = build_payload(doc, schema, marker) if schema else {}
            email = f"{marker}@example.test"
            password = "Cq!" + marker[-8:] + "Aa9"
            for key in list(body) or ["email", "username", "password", "name"]:
                low = key.lower()
                if "email" in low:
                    body[key] = email
                elif "user" in low and "name" in low or low in ("login", "handle"):
                    body[key] = marker
                elif "password" in low:
                    body[key] = password
            body.setdefault("email", email)
            body.setdefault("password", password)
            if not schema:
                body.setdefault("username", marker)
                body.setdefault("name", marker)
            for key in list(body):
                if "confirm" in key.lower():
                    body[key] = password
            resp = send_json(target, "POST", register.path, body, {})
            ok = resp is not None and resp.status_code in (200, 201)
            step("Register a new user", ok, f"POST {register.path} -> {show(resp)}",
                 **ctx_of("POST", register.path, resp, "registration succeeds", "201 or 200"))
            username = email if ok else username
            if ok:
                result.limit(f"A test account '{email}' was registered; most APIs have no endpoint to delete it "
                             "automatically, so remove it from the test environment if needed.")
                tok = ""
                try:
                    tok = extract_token(resp.json())
                except ValueError:
                    pass
                if tok:
                    headers = {"Authorization": f"Bearer {tok}"}
        else:
            step("Register a new user", Status.NOT_TESTED if not username else Status.PASSED,
                 "No public registration endpoint found" + ("; using the configured test account" if username else ""))
            blocked = "" if username else blocked

        login = cfg.auth_login_path or next((e.path for e in endpoints if e.method == "POST" and LOGIN.search(e.path)
                                             and not LOGOUT.search(e.path) and not REGISTER.search(e.path)), "")
        if login and username and password:
            resp, mode = try_login(target, login, username, password)
            token = ""
            if resp is not None and mode:
                try:
                    token = extract_token(resp.json())
                except ValueError:
                    token = ""
                cookies = resp.cookies if len(resp.cookies) else None
            ok = bool(mode) and bool(token or cookies)
            step("Log in", ok, f"POST {login} -> {show(resp)}" + ("" if ok else " (no token or session cookie returned)"),
                 **ctx_of("POST", login, resp, "login returns a token or session", "2xx with a token"))
            if token:
                headers = {"Authorization": f"Bearer {token}"}
        elif not headers:
            step("Log in", Status.NOT_TESTED, "No login endpoint or credentials are available")

        profile = next((e for e in endpoints if e.method == "GET" and PROFILE.search(e.path)), None)
        if profile and (headers or cookies):
            resp = target.request("GET", profile.path, headers=headers, cookies=cookies)
            step("Open own profile", resp is not None and resp.status_code == 200, f"GET {profile.path} -> {show(resp)}",
                 **ctx_of("GET", profile.path, resp, "signed-in user can read own profile", "200"))

        resources = [r for r in find_resources(endpoints) if "delete" in r.ops]
        ledger = Ledger(target, headers, cookies)
        try:
            if not resources:
                step("Create a record", Status.NOT_TESTED, "No resource with create, read and delete endpoints was found")
            else:
                self._record_journey(ctx, result, target, resources[0], headers, cookies, marker, ledger, step)
        finally:
            ledger.cleanup(result)

        logout = next((e for e in endpoints if LOGOUT.search(e.path)), None)
        if logout and (headers or cookies):
            resp = target.request(logout.method, logout.path, headers=headers, cookies=cookies)
            step("Log out", resp is not None and resp.status_code < 400, f"{logout.method} {logout.path} -> {show(resp)}",
                 **ctx_of(logout.method, logout.path, resp, "logout succeeds", "2xx"))
            protected = next((e for e in endpoints if e.method == "GET" and e.protected), None)
            if protected and cookies and resp is not None and resp.status_code < 400:
                after = target.request("GET", protected.path, cookies=cookies)
                if after is not None and after.status_code < 300:
                    result.add(Severity.MEDIUM, "Session still works after logout",
                               f"GET {protected.path} with the old session cookie returned {show(after)} after logout.",
                               "Invalidate the server-side session on logout.", rule="workflow.logout")

        done = sum(1 for t in result.tests if t.name.startswith("Step") and t.status == Status.PASSED)
        result.metrics["Workflow steps passed"] = f"{done} of {len(steps)}"
        result.metrics["HTTP requests sent"] = target.requests
        result.limit("The built-in journey covers the generic account and record lifecycle. Add your own business "
                     "workflows (orders, payments, approvals) in the API Client as chained requests.")

    def _record_journey(self, ctx, result, target, res, headers, cookies, marker, ledger, step) -> None:
        create = res.ops["create"]
        doc, schema = schema_for(ctx, "POST", create.path)
        payload = build_payload(doc, schema, marker) if schema else fallback_payload(res.name, marker)
        resp = send_json(target, "POST", create.path, payload, headers, cookies)
        rid = extract_id(resp, res.name) if resp is not None and resp.status_code in (200, 201) else None
        record = ledger.add(res, rid, payload)
        if not step(f"Create a record ({res.name})", bool(record), f"POST {create.path} -> {show(resp)}",
                    **ctx_of("POST", create.path, resp, "record is created with an id", "201 with an id")):
            if resp is not None and resp.status_code >= 500:
                result.add(Severity.HIGH, f"Workflow breaks when creating a {res.name}",
                           f"POST {create.path} returned {show(resp)} during the signed-in journey.",
                           "Check the server log for this request.", create.file, create.line, short(resp.text, 200),
                           "workflow.create")
            return
        path = res.item_path(record.rid)
        read = target.request("GET", path, headers=headers, cookies=cookies)
        step(f"Read the record ({res.name})", read is not None and read.status_code == 200, f"GET {path} -> {show(read)}",
             **ctx_of("GET", path, read, "record is readable", "200"))
        op = "PUT" if "update" in res.ops else "PATCH" if "patch" in res.ops else ""
        if op:
            body, key = update_payload(payload, marker)
            upd = send_json(target, op, path, body if op == "PUT" else {key: body[key]} if key else body, headers, cookies)
            ok = upd is not None and upd.status_code in (200, 202, 204)
            if ok and key:
                again = target.request("GET", path, headers=headers, cookies=cookies)
                try:
                    ok = again is not None and not mismatches({key: body[key]}, unwrap(again.json(), res.name))
                except ValueError:
                    ok = False
            step(f"Update the record ({res.name})", ok, f"{op} {path} -> {show(upd)}",
                 **ctx_of(op, path, upd, "update is saved", "2xx and the new value on read"))
        dele = target.request("DELETE", path, headers=headers, cookies=cookies)
        ok = dele is not None and dele.status_code in (200, 202, 204)
        if ok:
            record.deleted = True
        step(f"Delete the record ({res.name})", ok, f"DELETE {path} -> {show(dele)}",
             **ctx_of("DELETE", path, dele, "record is deleted", "2xx"))
