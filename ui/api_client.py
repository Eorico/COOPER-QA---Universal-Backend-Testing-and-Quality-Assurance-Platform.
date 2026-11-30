"""I. API Client - a Postman-style tool for sending requests to your API.

Build requests (method, URL with {{variables}}, params, headers, body, auth), send them, read the response
(pretty JSON, headers, timing, size), add tests (assertions) and pull values out of responses into variables
so requests can be chained into workflows. Endpoints are discovered from the project's code and from the
running API's OpenAPI/Swagger description. Requests marked "Include in assessment" run as Custom Tests.

Everything stays in memory for this session. Collections are saved only when you export one to a file.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict
from html import escape
from pathlib import Path
from typing import Optional

from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QHBoxLayout, QHeaderView,
                             QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSplitter,
                             QStackedWidget, QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout, QWidget)

from core import http_client as hc
from core.diagnosis import as_html, diagnose
from ui import icons, pixel, theme
from ui.widgets import Page, card, chip, label, on_theme, set_icon

METHOD_COLORS = {"GET": "GREEN", "POST": "AMBER", "PUT": "ACCENT", "PATCH": "VIOLET", "DELETE": "RED",
                 "HEAD": "GREY", "OPTIONS": "GREY"}
SPEC_PATHS = ["/openapi.json", "/v3/api-docs", "/swagger/v1/swagger.json", "/swagger.json", "/api-docs",
              "/api/docs-json", "/docs-json", "/api-json", "/api/openapi.json", "/api/schema/?format=json"]


def method_color(method: str) -> str:
    return getattr(theme, METHOD_COLORS.get(method.upper(), "GREY"))


# ---------------------------------------------------------------------- editable tables
class KVTable(QTableWidget):
    """Enabled / key / value rows; an empty row is always kept at the end for typing."""

    def __init__(self, key_hint: str = "Key", value_hint: str = "Value") -> None:
        super().__init__(0, 3)
        self.setHorizontalHeaderLabels(["On", key_hint, value_hint])
        self.verticalHeader().hide()
        h = self.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        self.itemChanged.connect(self._grow)
        self._loading = False
        self.set([])

    def _row(self, kv: hc.KeyValue) -> None:
        r = self.rowCount()
        self.insertRow(r)
        on = QTableWidgetItem()
        on.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
        on.setCheckState(Qt.Checked if kv.enabled else Qt.Unchecked)
        self.setItem(r, 0, on)
        self.setItem(r, 1, QTableWidgetItem(kv.key))
        self.setItem(r, 2, QTableWidgetItem(kv.value))

    def set(self, items: list[hc.KeyValue]) -> None:
        self._loading = True
        self.setRowCount(0)
        for kv in items:
            self._row(kv)
        self._row(hc.KeyValue())
        self._loading = False

    def get(self) -> list[hc.KeyValue]:
        out = []
        for r in range(self.rowCount()):
            key = (self.item(r, 1).text() if self.item(r, 1) else "").strip()
            value = self.item(r, 2).text() if self.item(r, 2) else ""
            if key:
                out.append(hc.KeyValue(key, value, self.item(r, 0).checkState() == Qt.Checked))
        return out

    def _grow(self, item) -> None:
        if self._loading:
            return
        last = self.rowCount() - 1
        if item.row() == last and item.column() > 0 and item.text().strip():
            self._loading = True
            self._row(hc.KeyValue())
            self._loading = False


class AssertTable(QTableWidget):
    def __init__(self) -> None:
        super().__init__(0, 4)
        self.setHorizontalHeaderLabels(["On", "Check", "JSON path / header", "Expected"])
        self.verticalHeader().hide()
        h = self.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        h.setSectionResizeMode(3, QHeaderView.Stretch)

    def add(self, a: Optional[hc.Assertion] = None) -> None:
        a = a or hc.Assertion()
        r = self.rowCount()
        self.insertRow(r)
        on = QTableWidgetItem()
        on.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
        on.setCheckState(Qt.Checked if a.enabled else Qt.Unchecked)
        self.setItem(r, 0, on)
        combo = QComboBox()
        for key, text in hc.ASSERTIONS.items():
            combo.addItem(text, key)
        combo.setCurrentIndex(max(0, list(hc.ASSERTIONS).index(a.kind) if a.kind in hc.ASSERTIONS else 0))
        self.setCellWidget(r, 1, combo)
        self.setItem(r, 2, QTableWidgetItem(a.target))
        self.setItem(r, 3, QTableWidgetItem(a.expected))

    def set(self, items: list[hc.Assertion]) -> None:
        self.setRowCount(0)
        for a in items:
            self.add(a)

    def get(self) -> list[hc.Assertion]:
        out = []
        for r in range(self.rowCount()):
            combo = self.cellWidget(r, 1)
            out.append(hc.Assertion(combo.currentData(), self.item(r, 2).text() if self.item(r, 2) else "",
                                    self.item(r, 3).text() if self.item(r, 3) else "",
                                    self.item(r, 0).checkState() == Qt.Checked))
        return out

    def remove_selected(self) -> None:
        for r in sorted({i.row() for i in self.selectedIndexes()}, reverse=True):
            self.removeRow(r)


class ExtractTable(QTableWidget):
    def __init__(self) -> None:
        super().__init__(0, 3)
        self.setHorizontalHeaderLabels(["Save into variable", "From", "JSON path / header name"])
        self.verticalHeader().hide()
        for i in range(3):
            self.horizontalHeader().setSectionResizeMode(i, QHeaderView.Stretch)

    def add(self, e: Optional[hc.Extraction] = None) -> None:
        e = e or hc.Extraction()
        r = self.rowCount()
        self.insertRow(r)
        self.setItem(r, 0, QTableWidgetItem(e.variable))
        combo = QComboBox()
        for key, text in (("json", "JSON body"), ("header", "Response header"), ("status", "Status code")):
            combo.addItem(text, key)
        combo.setCurrentIndex(["json", "header", "status"].index(e.source) if e.source in ("json", "header", "status") else 0)
        self.setCellWidget(r, 1, combo)
        self.setItem(r, 2, QTableWidgetItem(e.path))

    def set(self, items: list[hc.Extraction]) -> None:
        self.setRowCount(0)
        for e in items:
            self.add(e)

    def get(self) -> list[hc.Extraction]:
        out = []
        for r in range(self.rowCount()):
            var = (self.item(r, 0).text() if self.item(r, 0) else "").strip()
            if var:
                out.append(hc.Extraction(var, self.cellWidget(r, 1).currentData(), self.item(r, 2).text() if self.item(r, 2) else ""))
        return out

    def remove_selected(self) -> None:
        for r in sorted({i.row() for i in self.selectedIndexes()}, reverse=True):
            self.removeRow(r)


# ---------------------------------------------------------------------- background work
class SendWorker(QThread):
    done = pyqtSignal(object, object, object, object)    # request, response, assertion results, extracted

    def __init__(self, requests: list[hc.ApiRequest], env: dict, timeout: float, verify: bool) -> None:
        super().__init__()
        self.requests, self.env, self.timeout, self.verify = requests, env, timeout, verify
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        import httpx
        with httpx.Client(timeout=self.timeout, verify=self.verify, follow_redirects=False) as client:
            for req in self.requests:
                if self._stop:
                    break
                resp = hc.send(req, self.env, client=client)
                results = hc.evaluate(req.assertions, resp) if req.assertions else []
                got = hc.extract(req.extract, resp, self.env) if not resp.error else {}
                self.done.emit(req, resp, results, got)


class SpecWorker(QThread):
    """Fetch the running API's OpenAPI/Swagger description."""
    found = pyqtSignal(object, str)

    def __init__(self, base: str, verify: bool) -> None:
        super().__init__()
        self.base, self.verify = base.rstrip("/"), verify

    def run(self) -> None:
        import httpx
        try:
            with httpx.Client(timeout=8, verify=self.verify) as client:
                for path in SPEC_PATHS:
                    try:
                        resp = client.get(self.base + path)
                    except httpx.HTTPError:
                        continue
                    if resp.status_code == 200:
                        try:
                            doc = resp.json()
                        except ValueError:
                            continue
                        if isinstance(doc, dict) and doc.get("paths"):
                            self.found.emit(doc, path)
                            return
        except Exception as exc:  # noqa: BLE001
            self.found.emit(None, str(exc))
            return
        self.found.emit(None, "No OpenAPI/Swagger description was found at the usual paths.")


def requests_from_openapi(doc: dict) -> list[hc.ApiRequest]:
    from engines.crud_support import body_schema, build_payload
    out = []
    servers = doc.get("servers") or []
    prefix = doc.get("basePath", "") or ""
    if not prefix and servers and isinstance(servers[0], dict):
        from urllib.parse import urlsplit
        prefix = urlsplit(str(servers[0].get("url", ""))).path
    secured_globally = bool(doc.get("security"))
    for path, item in (doc.get("paths") or {}).items():
        if not isinstance(item, dict):
            continue
        for method, op in item.items():
            if method.upper() not in hc.METHODS or not isinstance(op, dict):
                continue
            url = "{{base_url}}" + (prefix.rstrip("/") + path).replace("{", "{{").replace("}", "}}")
            req = hc.ApiRequest(name=op.get("summary") or path, method=method.upper(), url=url)
            schema = body_schema(doc, op)
            if schema:
                req.body_mode = "json"
                req.body = json.dumps(build_payload(doc, schema, "sample"), indent=2)
            if ("security" in op and op["security"]) or ("security" not in op and secured_globally):
                req.auth_mode, req.auth_value = "bearer", "{{token}}"
            for param in op.get("parameters") or []:
                if isinstance(param, dict) and param.get("in") == "query":
                    req.params.append(hc.KeyValue(param.get("name", ""), "", bool(param.get("required"))))
            req.assertions = [hc.Assertion("status_lt", "", "400")]
            out.append(req)
    return out


# ---------------------------------------------------------------------- page
class ApiClientPage(Page):
    def __init__(self, main) -> None:
        super().__init__("API Client", "", scroll=False)
        self.main = main
        self.requests: list[hc.ApiRequest] = main.api_requests
        self.env: dict[str, str] = main.api_env
        self.history: list[tuple[hc.ApiRequest, hc.ApiResponse]] = []
        self.current: Optional[hc.ApiRequest] = None
        self.worker: Optional[SendWorker] = None
        self.runner_results: list = []
        self.last_response: Optional[hc.ApiResponse] = None
        self.last_results: list = []

        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._left())
        right = QSplitter(Qt.Vertical)
        right.addWidget(self._editor())
        right.addWidget(self._response())
        right.setStretchFactor(0, 3)
        right.setStretchFactor(1, 4)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([300, 900])
        self.body.addWidget(split, 1)
        on_theme(self, lambda: (self._recolor(), self._fill_collection(), self._fill_tree(), self._side_icons()))
        if not self.requests:
            self.requests.append(hc.ApiRequest(name="Health check", url="{{base_url}}/",
                                               assertions=[hc.Assertion("status_lt", "", "400")]))
        self._fill_collection()
        self.collection.setCurrentRow(0)

    # ------------------------------------------------------------------ left panel
    def _left(self) -> QWidget:
        box, bl = card(margins=10, spacing=8)
        box.setMinimumWidth(270)
        box.setMaximumWidth(380)
        self.side_tabs = QComboBox()       # dropdown that picks the panel below it
        self.side_tabs.setToolTip("Choose what the side panel shows")
        self.side_stack = QStackedWidget()
        self.side_tabs.currentIndexChanged.connect(self.side_stack.setCurrentIndex)
        bl.addWidget(self.side_tabs)
        # collection
        coll = QWidget()
        cl = QVBoxLayout(coll)
        cl.setContentsMargins(0, 8, 0, 0)
        self.collection = QListWidget()
        self.collection.setTextElideMode(Qt.ElideRight)
        self.collection.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.collection.currentRowChanged.connect(self._select)
        cl.addWidget(self.collection, 1)
        cl.addWidget(label("* = included in the next assessment", "muted"))
        row = QHBoxLayout()
        for text, icon_name, slot, tip in (("", "plus", self._new, "New request"), ("", "copy", self._duplicate, "Duplicate"),
                                           ("", "trash", self._delete, "Delete request"),
                                           ("", "upload", self._import, "Import a Postman collection"),
                                           ("", "download", self._export, "Export the collection (no secrets)")):
            b = set_icon(QPushButton(text), icon_name)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            row.addWidget(b)
        cl.addLayout(row)
        self.run_all = QPushButton("Run collection")
        self.run_all.setObjectName("primary")
        set_icon(self.run_all, "play")
        self.run_all.setToolTip("Send every request in order, sharing variables, and check all tests")
        self.run_all.clicked.connect(self._run_collection)
        cl.addWidget(self.run_all)
        self._side_page(coll, "Requests (collection)", "document")
        # discovered endpoints
        disc = QWidget()
        dl = QVBoxLayout(disc)
        dl.setContentsMargins(0, 8, 0, 0)
        dl.addWidget(label("Double-click to add a request.", "muted", wrap=True))
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemDoubleClicked.connect(self._from_endpoint)
        dl.addWidget(self.tree, 1)
        self.spec_btn = QPushButton("Import from running API")
        set_icon(self.spec_btn, "search")
        self.spec_btn.setToolTip("Read the OpenAPI/Swagger description from {{base_url}} and add every operation")
        self.spec_btn.clicked.connect(self._load_spec)
        dl.addWidget(self.spec_btn)
        self._side_page(disc, "Discover endpoints", "search")
        # history
        hist = QWidget()
        hl = QVBoxLayout(hist)
        hl.setContentsMargins(0, 8, 0, 0)
        self.history_list = QListWidget()
        self.history_list.setTextElideMode(Qt.ElideMiddle)
        self.history_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.history_list.itemDoubleClicked.connect(self._from_history)
        hl.addWidget(label("This session only. Double-click to open.", "muted", wrap=True))
        hl.addWidget(self.history_list, 1)
        self._side_page(hist, "History (this session)", "refresh")
        # variables
        var = QWidget()
        vl = QVBoxLayout(var)
        vl.setContentsMargins(0, 8, 0, 0)
        vl.addWidget(label("Use as {{name}} in any field. Values extracted from responses appear here.", "muted", wrap=True))
        self.vars = KVTable("Variable", "Value")
        self.vars.itemChanged.connect(lambda _: self._vars_to_env())
        vl.addWidget(self.vars, 1)
        self.verify = QCheckBox("Verify TLS certificates")
        self.verify.setChecked(True)
        vl.addWidget(self.verify)
        trow = QHBoxLayout()
        trow.addWidget(label("Timeout (s)", "muted"))
        self.timeout = QDoubleSpinBox()
        self.timeout.setRange(1, 300)
        self.timeout.setValue(30)
        trow.addWidget(self.timeout)
        trow.addStretch(1)
        vl.addLayout(trow)
        self._side_page(var, "Variables and settings", "sliders")
        bl.addWidget(self.side_stack, 1)
        return box

    def _side_page(self, widget: QWidget, title: str, icon_name: str) -> None:
        widget.layout().setContentsMargins(0, 4, 0, 0)
        self.side_stack.addWidget(widget)
        self.side_tabs.addItem(icons.icon(icon_name, theme.BTN_TEXT, size=16), title, icon_name)

    def _side_icons(self) -> None:
        for i in range(self.side_tabs.count()):
            self.side_tabs.setItemIcon(i, icons.icon(self.side_tabs.itemData(i), theme.BTN_TEXT, size=16))

    # ------------------------------------------------------------------ request editor
    def _editor(self) -> QWidget:
        box, el = card(margins=12, spacing=8)
        top = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("Request name")
        top.addWidget(self.name, 1)
        self.include = QCheckBox("Include in assessment")
        self.include.setToolTip("Run this request and its tests as part of the next assessment (Custom Tests module)")
        top.addWidget(self.include)
        el.addLayout(top)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.method = QComboBox()
        self.method.addItems(hc.METHODS)
        self.method.setFixedWidth(96)
        self.method.currentTextChanged.connect(self._recolor)
        self.url = QLineEdit()
        self.url.setPlaceholderText("{{base_url}}/api/items")
        self.url.returnPressed.connect(self._send)
        self.send_btn = QPushButton("Send")
        self.send_btn.setObjectName("primary")
        set_icon(self.send_btn, "send")
        self.send_btn.clicked.connect(self._send)
        save = set_icon(QPushButton(), "save")
        save.setToolTip("Save the request in this session's collection")
        save.clicked.connect(self._save)
        bar.addWidget(self.method)
        bar.addWidget(self.url, 1)
        bar.addWidget(self.send_btn)
        bar.addWidget(save)
        el.addLayout(bar)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("compact")
        self.tabs.setUsesScrollButtons(False)
        self.params = KVTable("Query parameter", "Value")
        self.headers = KVTable("Header", "Value")
        self.tabs.addTab(self.params, "Params")
        self.tabs.addTab(self.headers, "Headers")
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 6, 0, 0)
        mode_row = QHBoxLayout()
        self.body_mode = QComboBox()
        for key, text in (("none", "No body"), ("json", "JSON"), ("text", "Text"), ("form", "Form data"),
                          ("urlencoded", "x-www-form-urlencoded")):
            self.body_mode.addItem(text, key)
        self.body_mode.currentIndexChanged.connect(self._body_mode)
        mode_row.addWidget(self.body_mode)
        self.beautify = QPushButton("Beautify JSON")
        self.beautify.clicked.connect(self._beautify)
        mode_row.addWidget(self.beautify)
        mode_row.addStretch(1)
        bl.addLayout(mode_row)
        self.body_stack = QStackedWidget()
        self.body_text = QPlainTextEdit()
        self.body_text.setObjectName("code")
        self.body_text.setFont(pixel.font(14, mono=True))
        self.body_text.setPlaceholderText('{\n  "name": "example"\n}')
        self.form = KVTable("Field", "Value")
        none = label("This request has no body.", "muted")
        none.setAlignment(Qt.AlignCenter)
        self.body_stack.addWidget(none)
        self.body_stack.addWidget(self.body_text)
        self.body_stack.addWidget(self.form)
        bl.addWidget(self.body_stack, 1)
        self.tabs.addTab(body, "Body")
        auth = QWidget()
        al = QVBoxLayout(auth)
        al.setContentsMargins(0, 6, 0, 0)
        self.auth_mode = QComboBox()
        for key, text in (("none", "No auth"), ("bearer", "Bearer token"), ("basic", "Basic (user:password)"),
                          ("apikey", "API key header")):
            self.auth_mode.addItem(text, key)
        self.auth_value = QLineEdit()
        self.auth_value.setEchoMode(QLineEdit.Password)
        self.auth_value.setPlaceholderText("{{token}}   (kept in memory only, never exported)")
        self.auth_key = QLineEdit("X-API-Key")
        self.auth_key.setPlaceholderText("Header name for the API key")
        for w in (self.auth_mode, self.auth_value, self.auth_key):
            al.addWidget(w)
        al.addStretch(1)
        self.tabs.addTab(auth, "Auth")
        tests = QWidget()
        tl = QVBoxLayout(tests)
        tl.setContentsMargins(0, 6, 0, 0)
        self.asserts = AssertTable()
        tl.addWidget(self.asserts, 1)
        trow = QHBoxLayout()
        add = set_icon(QPushButton("Add test"), "plus")
        add.clicked.connect(lambda: self.asserts.add())
        rem = set_icon(QPushButton("Remove"), "trash")
        rem.clicked.connect(self.asserts.remove_selected)
        trow.addWidget(add)
        trow.addWidget(rem)
        trow.addStretch(1)
        tl.addLayout(trow)
        self.tabs.addTab(tests, "Tests")
        ext = QWidget()
        xl = QVBoxLayout(ext)
        xl.setContentsMargins(0, 6, 0, 0)
        xl.addWidget(label("Copy values from the response into variables for later requests, e.g. token from "
                           "$.access_token or id from $.id.", "muted", wrap=True))
        self.extract = ExtractTable()
        xl.addWidget(self.extract, 1)
        xrow = QHBoxLayout()
        xadd = set_icon(QPushButton("Add variable"), "plus")
        xadd.clicked.connect(lambda: self.extract.add())
        xrem = set_icon(QPushButton("Remove"), "trash")
        xrem.clicked.connect(self.extract.remove_selected)
        xrow.addWidget(xadd)
        xrow.addWidget(xrem)
        xrow.addStretch(1)
        xl.addLayout(xrow)
        self.tabs.addTab(ext, "Variables")
        el.addWidget(self.tabs, 1)
        return box

    # ------------------------------------------------------------------ response viewer
    def _response(self) -> QWidget:
        box, rl = card(margins=12, spacing=8)
        head = QHBoxLayout()
        head.addWidget(label("Response", "sectionTitle"))
        self.status = chip("No request sent yet")
        self.time = chip("")
        self.size = chip("")
        for w in (self.status, self.time, self.size):
            head.addWidget(w)
        self.size.hide()
        head.addStretch(1)
        copy = set_icon(QPushButton("Copy as cURL"), "copy")
        copy.clicked.connect(self._copy_curl)
        head.addWidget(copy)
        rl.addLayout(head)
        self.rtabs = QTabWidget()
        self.rtabs.setObjectName("compact")
        self.rtabs.setUsesScrollButtons(False)
        self.resp_body = QPlainTextEdit()
        self.resp_body.setReadOnly(True)
        self.resp_body.setFont(pixel.font(14, mono=True))
        self.resp_headers = QTableWidget(0, 2)
        self.resp_headers.setHorizontalHeaderLabels(["Header", "Value"])
        self.resp_headers.verticalHeader().hide()
        self.resp_headers.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.resp_headers.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.resp_tests = QTextBrowser()
        self.resp_diag = QTextBrowser()
        self.resp_curl = QPlainTextEdit()
        self.resp_curl.setReadOnly(True)
        self.resp_curl.setFont(pixel.font(14, mono=True))
        self.rtabs.addTab(self.resp_body, "Body")
        self.rtabs.addTab(self.resp_headers, "Headers")
        self.rtabs.addTab(self.resp_tests, "Test results")
        self.rtabs.addTab(self.resp_diag, "Diagnosis")
        self.rtabs.addTab(self.resp_curl, "cURL")
        rl.addWidget(self.rtabs, 1)
        return box

    # ------------------------------------------------------------------ data <-> editor
    def refresh(self) -> None:
        cfg_url = getattr(self.main.pages.get("config"), "url", None) if hasattr(self.main, "pages") else None
        base = cfg_url.text().strip().rstrip("/") if cfg_url is not None else ""
        if base and not self.env.get("base_url"):
            self.env["base_url"] = base
        self.env.setdefault("base_url", "http://localhost:8000")
        self._env_to_vars()
        self._fill_tree()
        if not self.requests:
            self.requests.append(hc.ApiRequest(name="Health check", url="{{base_url}}/",
                                               assertions=[hc.Assertion("status_lt", "", "400")]))
            self.current = None
        self._fill_collection()
        if self.current is None:
            self.collection.setCurrentRow(0)
            self._select(0)

    def _env_to_vars(self) -> None:
        self.vars.set([hc.KeyValue(k, v) for k, v in self.env.items()])

    def _vars_to_env(self) -> None:
        if self.vars._loading:
            return
        self.env.clear()
        self.env.update({kv.key: kv.value for kv in self.vars.get() if kv.enabled})

    def _fill_collection(self) -> None:
        self.collection.blockSignals(True)
        row = self.collection.currentRow()
        self.collection.clear()
        for r in self.requests:
            item = QListWidgetItem(("* " if r.include_in_assessment else "  ") + f"{r.method:<7}{r.name}")
            item.setToolTip(f"{r.method} {r.url}" + (" (included in the next assessment)"
                                                     if r.include_in_assessment else ""))
            item.setForeground(QColor(method_color(r.method)))
            self.collection.addItem(item)
        if 0 <= row < self.collection.count():
            self.collection.setCurrentRow(row)
        self.collection.blockSignals(False)
        if (self.current is None or self.current not in self.requests) and 0 <= self.collection.currentRow() < len(self.requests):
            self.current = None
            self._select(self.collection.currentRow())

    def _fill_tree(self) -> None:
        self.tree.clear()
        project = self.main.project
        if not project or not project.endpoints:
            QTreeWidgetItem(self.tree, ["Load a project to list its endpoints"])
            return
        groups: dict[str, QTreeWidgetItem] = {}
        for e in project.endpoints:
            seg = next((s for s in e.path.split("/") if s and not re.fullmatch(r"api|v\d+", s)), "/")
            parent = groups.get(seg)
            if parent is None:
                parent = QTreeWidgetItem(self.tree, [seg])
                groups[seg] = parent
            item = QTreeWidgetItem(parent, [f"{e.method:<7}{e.path}"])
            item.setData(0, Qt.UserRole, (e.method, e.path, bool(e.protected)))
            item.setForeground(0, QColor(method_color(e.method)))
        self.tree.expandAll()

    def _select(self, row: int) -> None:
        if self.current is not None:
            self._editor_to(self.current)
        if 0 <= row < len(self.requests):
            self.current = self.requests[row]
            self._to_editor(self.current)

    def _to_editor(self, r: hc.ApiRequest) -> None:
        self.name.setText(r.name)
        self.method.setCurrentText(r.method)
        self.url.setText(r.url)
        self.params.set(r.params)
        self.headers.set(r.headers)
        self.body_mode.setCurrentIndex(max(0, [self.body_mode.itemData(i) for i in range(self.body_mode.count())].index(r.body_mode)))
        self.body_text.setPlainText(r.body)
        self.form.set(r.form)
        self.auth_mode.setCurrentIndex(max(0, list(hc.AUTH_MODES).index(r.auth_mode)))
        self.auth_value.setText(r.auth_value)
        self.auth_key.setText(r.auth_key)
        self.asserts.set(r.assertions)
        self.extract.set(r.extract)
        self.include.setChecked(r.include_in_assessment)
        self._body_mode()
        self._recolor()

    def _editor_to(self, r: hc.ApiRequest) -> None:
        r.name = self.name.text().strip() or f"{self.method.currentText()} request"
        r.method = self.method.currentText()
        r.url = self.url.text().strip()
        r.params = self.params.get()
        r.headers = self.headers.get()
        r.body_mode = self.body_mode.currentData()
        r.body = self.body_text.toPlainText()
        r.form = self.form.get()
        r.auth_mode = self.auth_mode.currentData()
        r.auth_value = self.auth_value.text()
        r.auth_key = self.auth_key.text().strip() or "X-API-Key"
        r.assertions = self.asserts.get()
        r.extract = self.extract.get()
        r.include_in_assessment = self.include.isChecked()

    def _save(self) -> None:
        if self.current is None:
            return
        self._editor_to(self.current)
        self._fill_collection()
        self.main.statusBar().showMessage("Request saved in this session's collection (memory only).", 4000)

    def _body_mode(self) -> None:
        mode = self.body_mode.currentData()
        self.body_stack.setCurrentIndex({"none": 0, "json": 1, "text": 1}.get(mode, 2))
        self.beautify.setVisible(mode == "json")

    def _beautify(self) -> None:
        try:
            self.body_text.setPlainText(json.dumps(json.loads(self.body_text.toPlainText()), indent=2, ensure_ascii=False))
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid JSON", f"The body is not valid JSON:\n{exc}")

    def _recolor(self) -> None:
        col = method_color(self.method.currentText())
        self.method.setStyleSheet(f"QComboBox {{ color: {col}; font-weight: 700; }}")

    # ------------------------------------------------------------------ collection actions
    def _new(self, req: Optional[hc.ApiRequest] = None) -> None:
        if self.current is not None:
            self._editor_to(self.current)
        self.requests.append(req if isinstance(req, hc.ApiRequest) else hc.ApiRequest())
        self.current = None
        self._fill_collection()
        self.collection.setCurrentRow(len(self.requests) - 1)
        if self.current is None:
            self._select(len(self.requests) - 1)

    def _duplicate(self) -> None:
        if self.current is not None:
            self._editor_to(self.current)
            self._new(self.current.copy())

    def _delete(self) -> None:
        row = self.collection.currentRow()
        if 0 <= row < len(self.requests):
            del self.requests[row]
            self.current = None
            if not self.requests:
                self.requests.append(hc.ApiRequest())
            self._fill_collection()
            self.collection.setCurrentRow(min(row, len(self.requests) - 1))

    def _from_endpoint(self, item: QTreeWidgetItem, _col: int) -> None:
        data = item.data(0, Qt.UserRole)
        if not data:
            return
        method, path, protected = data
        url = "{{base_url}}" + re.sub(r"\{([^}]+)\}|:(\w+)|<(?:\w+:)?(\w+)>",
                                      lambda m: "{{" + (m.group(1) or m.group(2) or m.group(3)).split(":")[0] + "}}", path)
        req = hc.ApiRequest(name=path, method=method, url=url,
                            assertions=[hc.Assertion("status_lt", "", "400")])
        if protected:
            req.auth_mode, req.auth_value = "bearer", "{{token}}"
        if method in ("POST", "PUT", "PATCH"):
            req.body_mode, req.body = "json", "{\n  \n}"
        self._new(req)

    def _from_history(self, item: QListWidgetItem) -> None:
        idx = self.history_list.row(item)
        if 0 <= idx < len(self.history):
            req, resp = self.history[idx]
            self._new(hc.request_from_dict({**asdict(req), "name": req.name + " (from history)"}))
            self._show_response(resp, [])

    def _load_spec(self) -> None:
        base = hc.substitute("{{base_url}}", self.env)
        if "{{" in base:
            QMessageBox.information(self, "Base URL", "Set the base_url variable first (Variables tab).")
            return
        self.spec_btn.setEnabled(False)
        self.spec_btn.setText("Looking for OpenAPI...")
        self._spec_worker = SpecWorker(base, self.verify.isChecked())
        self._spec_worker.found.connect(self._spec_found)
        self._spec_worker.start()

    def _spec_found(self, doc, where: str) -> None:
        self.spec_btn.setEnabled(True)
        self.spec_btn.setText("Import from running API")
        if not doc:
            QMessageBox.information(self, "No API description", where)
            return
        reqs = requests_from_openapi(doc)
        if self.current is not None:
            self._editor_to(self.current)
        self.requests.extend(reqs)
        self._fill_collection()
        self.side_tabs.setCurrentIndex(0)
        self.main.statusBar().showMessage(f"Added {len(reqs)} requests from {where}.", 6000)

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import a Postman collection", str(Path.home()),
                                              "Collection (*.json);;All files (*)")
        if not path:
            return
        try:
            reqs, variables = hc.import_collection(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Import failed", str(exc))
            return
        if self.current is not None:
            self._editor_to(self.current)
        self.requests.extend(reqs)
        for k, v in variables.items():
            self.env.setdefault(k, v)
        self._env_to_vars()
        self._fill_collection()
        self.main.statusBar().showMessage(f"Imported {len(reqs)} requests.", 5000)

    def _export(self) -> None:
        if self.current is not None:
            self._editor_to(self.current)
        path, _ = QFileDialog.getSaveFileName(self, "Export collection", str(Path.home() / "cooperqa_collection.json"),
                                              "Postman collection (*.json)")
        if not path:
            return
        try:
            Path(path).write_text(hc.export_collection(self.requests, self.env), encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(self, "Export failed", str(exc))
            return
        self.main.statusBar().showMessage(f"Collection exported to {path} (auth values and secret variables left out).", 8000)

    def _copy_curl(self) -> None:
        if self.current is None:
            return
        self._editor_to(self.current)
        text = hc.to_curl(self.current, self.env)
        QApplication.clipboard().setText(text)
        self.resp_curl.setPlainText(text)
        self.main.statusBar().showMessage("cURL command copied (auth values hidden).", 4000)

    # ------------------------------------------------------------------ sending
    def _busy(self, busy: bool) -> None:
        self.send_btn.setEnabled(not busy)
        self.run_all.setEnabled(not busy)
        self.send_btn.setText("Sending..." if busy else "Send")

    def _send(self) -> None:
        if self.current is None or (self.worker and self.worker.isRunning()):
            return
        self._editor_to(self.current)
        self._fill_collection()
        self.runner_results = []
        self._start([self.current])

    def _run_collection(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        if self.current is not None:
            self._editor_to(self.current)
        self.runner_results = []
        self._start(list(self.requests), collection=True)

    def _start(self, reqs: list[hc.ApiRequest], collection: bool = False) -> None:
        self._busy(True)
        self._collection_run = collection
        self.worker = SendWorker(reqs, self.env, self.timeout.value(), self.verify.isChecked())
        self.worker.done.connect(self._on_done)
        self.worker.finished.connect(self._on_finished)
        self.worker.start()

    def _on_done(self, req, resp, results, extracted) -> None:
        self.history.insert(0, (req, resp))
        del self.history[50:]
        item = QListWidgetItem(f"{resp.status or 'ERR':<5}{req.method:<7}{resp.url}")
        item.setForeground(QColor(theme.GREEN if resp.status and resp.status < 400 else theme.RED))
        self.history_list.insertItem(0, item)
        if extracted:
            self._env_to_vars()
        if self._collection_run:
            self.runner_results.append((req, resp, results))
        else:
            self._show_response(resp, results, extracted)

    def _on_finished(self) -> None:
        self._busy(False)
        if self._collection_run:
            self._show_run_summary()

    def _show_response(self, resp: hc.ApiResponse, results: list, extracted: Optional[dict] = None) -> None:
        self.last_response, self.last_results = resp, results
        if resp.error:
            self.status.setText("Error")
            self.status.setStyleSheet(f"color: {theme.RED};")
            self.time.setText(f"{resp.elapsed_ms:.0f} ms")
            self.size.hide()
            self.resp_body.setPlainText(resp.error)
        else:
            col = theme.GREEN if resp.status < 300 else theme.AMBER if resp.status < 400 else theme.RED
            self.status.setText(f"{resp.status} {resp.reason}")
            self.status.setStyleSheet(f"color: {col}; font-weight: 700;")
            self.time.setText(f"{resp.elapsed_ms:.0f} ms")
            self.size.setText(f"{resp.size:,} B" if resp.size < 10240 else f"{resp.size / 1024:.1f} KB")
            self.size.show()
            self.resp_body.setPlainText(hc.pretty(resp)[:500_000])
        self.resp_headers.setRowCount(len(resp.headers))
        for i, (k, v) in enumerate(resp.headers):
            self.resp_headers.setItem(i, 0, QTableWidgetItem(k))
            self.resp_headers.setItem(i, 1, QTableWidgetItem(v))
        passed = sum(1 for r in results if r.passed)
        rows = "".join(f"<p style='margin:0 0 6px 0;'>{self._badge(r.passed)} {escape(r.message)}"
                       f"<br><span style='color:{theme.MUTED};'>actual: {escape(r.actual)}</span></p>" for r in results)
        html = (f"<p><b>{passed} of {len(results)} tests passed</b></p>{rows}"
                if results else "<p>No tests on this request. Add some on the Tests tab.</p>")
        if extracted:
            html += "<p><b>Variables set:</b> " + ", ".join(f"{escape(k)} = {escape(v[:60])}" for k, v in extracted.items()) + "</p>"
        self.resp_tests.setHtml(html)
        self.resp_curl.setPlainText(hc.to_curl(self.current, self.env) if self.current else "")
        failed = [r for r in results if not r.passed]
        if resp.error or resp.status >= 400 or failed:
            first = failed[0] if failed else None
            d = diagnose(self.current.name if self.current else "", resp.error or f"HTTP {resp.status}",
                         {"endpoint": f"{resp.method} {resp.url}", "assertion": first.message if first else "",
                          "expected": first.assertion.expected if first else "", "actual": first.actual if first else
                          (resp.error or f"HTTP {resp.status}"), "status_code": resp.status or None, "body": resp.text[:2000]})
            self.resp_diag.setHtml(as_html(d, theme.MUTED, theme.ACCENT))
            if failed or resp.error:
                self.rtabs.setCurrentIndex(3 if resp.error else 2)
        else:
            self.resp_diag.setHtml("<p>Nothing to diagnose: the request succeeded and every test passed.</p>")
            self.rtabs.setCurrentIndex(0)

    @staticmethod
    def _badge(good: bool) -> str:
        return (f"<span style='color:{theme.GREEN if good else theme.RED}; font-weight:bold;'>"
                f"{'PASS' if good else 'FAIL'}</span>")

    def _show_run_summary(self) -> None:
        total = len(self.runner_results)
        ok = sum(1 for _, resp, results in self.runner_results
                 if not resp.error and all(r.passed for r in results) and (results or resp.status < 400))
        rows = []
        for req, resp, results in self.runner_results:
            good = not resp.error and all(r.passed for r in results) and (results or resp.status < 400)
            fails = "".join(f"<br><span style='color:{theme.RED};'>&nbsp;&nbsp;failed: {escape(r.message)} "
                            f"(actual {escape(r.actual)})</span>" for r in results if not r.passed)
            outcome = escape(resp.error[:80]) if resp.error else f"HTTP {resp.status}"
            rows.append(f"<p style='margin:0 0 6px 0;'>{self._badge(good)} <b>{escape(req.method)}</b> {escape(req.name)}"
                        f"<br><span style='color:{theme.MUTED};'>&nbsp;&nbsp;{outcome} &middot; {resp.elapsed_ms:.0f} ms</span>"
                        f"{fails}</p>")
        self.resp_tests.setHtml(f"<h3>Collection run: {ok} of {total} requests passed</h3>" + "".join(rows))
        self.rtabs.setCurrentIndex(2)
        first_bad = next(((req, resp, res) for req, resp, res in self.runner_results
                          if resp.error or any(not r.passed for r in res) or (not res and resp.status >= 400)), None)
        if first_bad:
            req, resp, res = first_bad
            bad = next((r for r in res if not r.passed), None)
            d = diagnose(req.name, resp.error or f"HTTP {resp.status}",
                         {"endpoint": f"{resp.method} {resp.url}", "assertion": bad.message if bad else "",
                          "expected": bad.assertion.expected if bad else "", "actual": bad.actual if bad else str(resp.status),
                          "status_code": resp.status or None, "body": resp.text[:2000]})
            self.resp_diag.setHtml(f"<p>First failing request: <b>{escape(req.name)}</b></p>" + as_html(d, theme.MUTED, theme.ACCENT))
        self.status.setText(f"{ok}/{total} passed")
        self.status.setStyleSheet(f"color: {theme.GREEN if ok == total else theme.RED}; font-weight: 700;")
        self.time.setText(f"{sum(r[1].elapsed_ms for r in self.runner_results):.0f} ms total")
        self.size.hide()

    def included(self) -> list[hc.ApiRequest]:
        if self.current is not None:
            self._editor_to(self.current)
        return [r for r in self.requests if r.include_in_assessment]

