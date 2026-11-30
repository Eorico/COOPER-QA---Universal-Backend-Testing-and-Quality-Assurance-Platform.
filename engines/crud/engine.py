"""CRUD Lifecycle Tester - create, read, update and delete each REST resource with generated payloads.

Valid payloads come from the OpenAPI request schema (or common field names when none is published).
Invalid payloads (empty, missing required fields, wrong types, too long, malformed JSON) must be rejected
with 4xx. Only records created here are touched, and all of them are deleted again at the end.
"""
from __future__ import annotations

import uuid

from core.models import EngineResult, Severity, Status
from engines.base_engine import BaseEngine, EngineContext
from engines.common import all_endpoints, get_auth, require_target, short
from engines.crud_support import (Ledger, build_payload, ctx_of, extract_id, fallback_payload, find_resources, invalid_payloads,
                                  mismatches, run_marker, schema_for, send_json, show, unwrap, update_payload,
                                  writes_allowed)

MAX_RESOURCES = 6


class CrudEngine(BaseEngine):
    id = "crud"
    name = "CRUD Lifecycle Tester"
    category = "CRUD Lifecycle"
    description = ("Generates valid and invalid payloads and tests the full create, read, update and delete "
                   "lifecycle of each resource (test environments only; cleans up after itself).")
    needs_target = True

    def run(self, ctx: EngineContext, result: EngineResult) -> None:
        if not writes_allowed(ctx, result, "CRUD testing"):
            return
        target = require_target(ctx, result, "CRUD testing")
        if not target:
            return
        resources = find_resources(all_endpoints(ctx))
        result.metrics["Resources with a create + read endpoint"] = len(resources)
        if not resources:
            result.inconclusive("No REST resource with both a create (POST /items) and a read (GET /items/{id}) "
                                "endpoint was discovered, so there was no lifecycle to test.")
            return
        auth = get_auth(ctx)
        headers, cookies = auth.headers, auth.cookies
        ledger = Ledger(target, headers, cookies)
        ctx.shared["crud_resources"] = resources
        try:
            for n, res in enumerate(resources[:MAX_RESOURCES]):
                ctx.check()
                ctx.log(f"CRUD lifecycle for {res.collection} ...")
                self._lifecycle(ctx, result, target, res, headers, cookies, ledger)
                ctx.progress(int(90 * (n + 1) / min(len(resources), MAX_RESOURCES)))
        finally:
            ledger.cleanup(result)
        result.metrics["HTTP requests sent"] = target.requests
        if len(resources) > MAX_RESOURCES:
            result.limit(f"{len(resources)} resources were found; the first {MAX_RESOURCES} were tested.")
        result.limit("Payloads are generated from the published schema; business rules that need specific related "
                     "records (for example an existing customer id) may cause valid-looking payloads to be rejected.")

    def _lifecycle(self, ctx, result: EngineResult, target, res, headers, cookies, ledger: Ledger) -> None:
        create = res.ops["create"]
        marker = run_marker()
        doc, schema = schema_for(ctx, "POST", create.path)
        payload = __import__("engines.crud_support", fromlist=["build_payload"]).build_payload(doc, schema, marker) \
            if schema else fallback_payload(res.name, marker)
        label = res.name
        if not schema:
            result.limit(f"No request schema is published for POST {create.path}; a generic payload was used.")

        # ---- create -------------------------------------------------------------------------------
        resp = send_json(target, "POST", create.path, payload, headers, cookies)
        created = resp is not None and resp.status_code in (200, 201)
        rid = extract_id(resp, res.name) if created else None
        result.test(f"[{label}] Create with a valid payload", created and bool(rid),
                    f"POST {create.path} -> {show(resp)}" + ("" if rid or not created else ", but no id was returned"),
                    **ctx_of("POST", create.path, resp, "valid payload is accepted and an id is returned", "201 or 200 with an id"))
        if created and resp.status_code == 200:
            result.test(f"[{label}] Create returns 201 Created", Status.WARNING, "HTTP 200 instead of 201")
        record = ledger.add(res, rid, payload)
        if resp is not None and resp.status_code >= 500:
            result.add(Severity.HIGH, f"Creating a {label} crashes the server", f"POST {create.path} returned {show(resp)} "
                       "for a schema-valid payload.", "Check the server log; validate and handle the input.",
                       create.file, create.line, short(resp.text, 200), "crud.create")
        if not record:
            for step in ("Read", "Update", "Delete"):
                result.test(f"[{label}] {step}", Status.NOT_TESTED, "Skipped because the record could not be created")
        else:
            self._read_update_delete(result, target, res, record, headers, cookies, marker)

        # ---- invalid payloads ------------------------------------------------------------------------
        rejected, accepted, crashed = 0, [], []
        for title, body in invalid_payloads(doc, schema, payload):
            ctx.check()
            bad = send_json(target, "POST", create.path, body, headers, cookies)
            if bad is None:
                continue
            if 400 <= bad.status_code < 500:
                rejected += 1
            elif bad.status_code >= 500:
                crashed.append((title, bad))
            else:
                accepted.append((title, bad))
                ledger.add(res, extract_id(bad, res.name), {})
        total = rejected + len(accepted) + len(crashed)
        if total:
            ok = not accepted and not crashed
            first = (crashed or accepted or [("", None)])[0]
            result.test(f"[{label}] Invalid payloads are rejected with 4xx", ok,
                        f"{rejected} of {total} rejected" + (f"; accepted: {', '.join(t for t, _ in accepted[:4])}" if accepted else "")
                        + (f"; server error: {', '.join(t for t, _ in crashed[:4])}" if crashed else ""),
                        **(ctx_of("POST", create.path, first[1], f"{first[0]} is rejected", "400 or 422") if first[1] is not None else {}))
        for title, bad in crashed[:3]:
            result.add(Severity.MEDIUM, f"Invalid input crashes POST {create.path} ({title})",
                       f"The server answered {show(bad)} instead of a 4xx validation error.",
                       "Validate request bodies and return 400/422 for invalid input.", create.file, create.line,
                       short(bad.text, 200), "crud.invalid-crash")
        if accepted:
            result.add(Severity.MEDIUM, f"POST {create.path} accepts invalid data",
                       "These invalid payloads were stored instead of rejected: " + ", ".join(t for t, _ in accepted[:6]) + ".",
                       "Add server-side validation for required fields, types, lengths and formats.",
                       create.file, create.line, rule="crud.invalid-accepted")

        # ---- unknown id -------------------------------------------------------------------------------
        missing_id = "999999999" if not record or str(record.rid).isdigit() else str(uuid.uuid4())
        path = res.item_path(missing_id)
        miss = target.request("GET", path, headers=headers, cookies=cookies)
        if miss is not None:
            result.test(f"[{label}] Unknown id returns 404", miss.status_code in (404, 410),
                        f"GET {path} -> {show(miss)}", **ctx_of("GET", path, miss, "unknown id returns 404", "404"))
            if miss.status_code >= 500:
                result.add(Severity.MEDIUM, f"Unknown {label} id causes a server error",
                           f"GET {path} returned {show(miss)}.", "Return 404 when a record does not exist.",
                           res.ops["read"].file, res.ops["read"].line, short(miss.text, 160), "crud.missing")

    def _read_update_delete(self, result, target, res, record, headers, cookies, marker) -> None:
        label = res.name
        path = res.item_path(record.rid)
        read = target.request("GET", path, headers=headers, cookies=cookies)
        ok = read is not None and read.status_code == 200
        diff = []
        if ok:
            try:
                diff = mismatches(record.payload, unwrap(read.json(), res.name))
            except ValueError:
                diff = ["response is not JSON"]
        result.test(f"[{label}] Read back the created record", ok and not diff,
                    f"GET {path} -> {show(read)}" + (f"; differences: {'; '.join(diff[:4])}" if diff else ""),
                    **ctx_of("GET", path, read, "record is readable and matches what was sent", "200 with the same values"))
        if diff:
            result.add(Severity.MEDIUM, f"{label}: stored values differ from what was sent",
                       "After creating a record, reading it back returned different values: " + "; ".join(diff[:5]),
                       "Check mapping between the request model, the entity and the response model.", rule="crud.roundtrip")

        list_op = res.ops.get("list")
        if list_op:
            lst = target.request("GET", res.collection, headers=headers, cookies=cookies)
            listed = lst is not None and lst.status_code == 200 and str(record.rid) in lst.text
            result.test(f"[{label}] New record appears in the list", Status.PASSED if listed else Status.WARNING,
                        f"GET {res.collection} -> {show(lst)}" + ("" if listed else " (record id not found; the list may be paginated)"),
                        **ctx_of("GET", res.collection, lst, "list contains the new id", "id present"))

        op = res.ops.get("update") or res.ops.get("patch")
        if op:
            method = "PUT" if "update" in res.ops else "PATCH"
            body, key = update_payload(record.payload, marker)
            upd = send_json(target, method, path, body if method == "PUT" else ({key: body[key]} if key else body),
                            headers, cookies)
            updated = upd is not None and upd.status_code in (200, 202, 204)
            changed = True
            if updated and key:
                again = target.request("GET", path, headers=headers, cookies=cookies)
                try:
                    data = unwrap(again.json(), res.name) if again is not None else {}
                    changed = not mismatches({key: body[key]}, data)
                except ValueError:
                    changed = False
                if changed:
                    record.payload = body
            result.test(f"[{label}] Update the record ({method})", updated and changed,
                        f"{method} {path} -> {show(upd)}" + ("" if changed else f"; the change to '{key}' was not saved"),
                        **ctx_of(method, path, upd, "update is accepted and persisted", "2xx and the new value on read"))
        else:
            result.test(f"[{label}] Update the record", Status.NOT_TESTED, "No PUT or PATCH endpoint for this resource")

        if "delete" in res.ops:
            dele = target.request("DELETE", path, headers=headers, cookies=cookies)
            deleted = dele is not None and dele.status_code in (200, 202, 204)
            gone = target.request("GET", path, headers=headers, cookies=cookies) if deleted else None
            really = gone is not None and gone.status_code in (404, 410)
            if deleted:
                record.deleted = True
            result.test(f"[{label}] Delete the record", deleted and really,
                        f"DELETE {path} -> {show(dele)}" + (f", then GET -> {show(gone)}" if deleted else ""),
                        **ctx_of("DELETE", path, gone if deleted else dele, "record is deleted and no longer readable",
                                 "2xx, then 404 on read"))
            if deleted and not really and gone is not None and gone.status_code == 200:
                result.add(Severity.LOW, f"{label}: deleted record is still readable",
                           "DELETE succeeded but the record can still be fetched (soft delete exposed through the API?).",
                           "Filter soft-deleted records from reads, or return 404/410 for them.", rule="crud.delete")
        else:
            result.test(f"[{label}] Delete the record", Status.NOT_TESTED, "No DELETE endpoint for this resource")
