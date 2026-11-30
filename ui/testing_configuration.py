"""C. Testing Configuration - choose modules, target and options."""
from __future__ import annotations

from PyQt5.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QSpinBox

from core.models import RunConfig
from engines import all_engines
from ui import theme
from ui.widgets import Page, banner, card, label, icon_label, section_title, set_icon
from ui.icons import ENGINE_ICONS
from utils.validators import validate_url


class TestingConfigurationPage(Page):
    __test__ = False

    def __init__(self, main) -> None:
        super().__init__("Testing Configuration", "Select individual modules or run a complete assessment.")
        self.main = main
        self.engines = all_engines()

        modules_card, ml = card()
        head = QHBoxLayout()
        head.addLayout(section_title("Testing modules", "grid"), 1)
        all_btn = QPushButton("Select all")
        none_btn = QPushButton("Clear")
        static_btn = QPushButton("Static analysis only")
        static_btn.setToolTip("Modules that work from source code alone, without a running application.")
        all_btn.clicked.connect(lambda: self._set_all(True))
        none_btn.clicked.connect(lambda: self._set_all(False))
        static_btn.clicked.connect(self._static_only)
        set_icon(static_btn, "search")
        set_icon(all_btn, "check")
        set_icon(none_btn, "x")
        for b in (static_btn, all_btn, none_btn):
            head.addWidget(b)
        ml.addLayout(head)
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(12)
        self.boxes: dict[str, QCheckBox] = {}
        for i, engine in enumerate(self.engines):
            box = QCheckBox(engine.name.replace("&", "&&"))
            box.setChecked(True)
            box.toggled.connect(lambda _: self._sync())
            self.boxes[engine.id] = box
            cellw, cl = card(margins=0, spacing=2)
            cellw.setObjectName("")
            top_row = QHBoxLayout()
            top_row.setSpacing(6)
            top_row.addWidget(box)
            top_row.addWidget(icon_label(ENGINE_ICONS.get(engine.id, "cog"), "ACCENT", 16))
            top_row.addStretch(1)
            cl.addLayout(top_row)
            note = engine.description + ("  Needs a running application." if engine.needs_target else "")
            desc = label(note, "muted", wrap=True)
            desc.setContentsMargins(26, 0, 0, 0)
            cl.addWidget(desc)
            grid.addWidget(cellw, i // 2, i % 2)
        ml.addLayout(grid)
        self.body.addWidget(modules_card)

        target_card, tl = card()
        tl.addLayout(section_title("Running application (optional)", "plug"))
        tl.addWidget(label("Live modules send requests to this address. Leave it empty to run source-code analysis only. "
                           "COOPER QA does not start your application for you.", "muted", wrap=True))
        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        self.url = QLineEdit()
        self.url.setPlaceholderText("http://localhost:8000")
        self.login_path = QLineEdit()
        self.login_path.setPlaceholderText("/api/auth/login")
        self.username = QLineEdit()
        self.username.setPlaceholderText("test account username or e-mail")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText("test account password")
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.Password)
        self.token.setPlaceholderText("or paste a bearer token instead of logging in")
        self.db_url = QLineEdit()
        self.db_url.setEchoMode(QLineEdit.Password)
        self.db_url.setPlaceholderText("postgresql://user:password@localhost:5432/dbname   (read-only test: SELECT 1)")
        rows = [("Base URL", self.url), ("Login path", self.login_path), ("Username", self.username),
                ("Password", self.password), ("Bearer token", self.token), ("Database connection", self.db_url)]
        for i, (caption, widget) in enumerate(rows):
            form.addWidget(label(caption, "muted"), i, 0)
            form.addWidget(widget, i, 1)
        form.setColumnStretch(1, 1)
        tl.addLayout(form)
        tl.addWidget(label("Use a dedicated test account and a non-production database. Credentials stay in memory "
                           "for this run only and are never written to disk.", "muted", wrap=True))
        self.verify_tls = QCheckBox("Verify TLS certificates (turn off only for local self-signed certificates)")
        self.verify_tls.setChecked(True)
        tl.addWidget(self.verify_tls)
        self.body.addWidget(target_card)

        write_card, wl = card()
        wl.addLayout(section_title("Write tests and access control", "cycle"))
        wl.addWidget(banner("CRUD lifecycle, business workflow and data consistency tests create, update and delete "
                            "records through the API. Only use a test environment. COOPER QA only changes records it "
                            "created itself in this run and deletes them again afterwards.", warn=True))
        self.allow_writes = QCheckBox("The target is a test environment: allow CRUD, workflow and data consistency tests")
        self.allow_writes.toggled.connect(lambda _: self._sync())
        wl.addWidget(self.allow_writes)
        wform = QGridLayout()
        wform.setHorizontalSpacing(12)
        wform.setVerticalSpacing(8)
        self.low_user = QLineEdit()
        self.low_user.setPlaceholderText("second test account with fewer rights (for role and IDOR checks)")
        self.low_pass = QLineEdit()
        self.low_pass.setEchoMode(QLineEdit.Password)
        self.low_pass.setPlaceholderText("its password")
        self.expired = QLineEdit()
        self.expired.setEchoMode(QLineEdit.Password)
        self.expired.setPlaceholderText("optional: an expired token, to confirm expiry is enforced")
        for i, (caption, widget) in enumerate((("Low-privilege user", self.low_user), ("Its password", self.low_pass),
                                               ("Expired token", self.expired))):
            wform.addWidget(label(caption, "muted"), i, 0)
            wform.addWidget(widget, i, 1)
        wform.setColumnStretch(1, 1)
        wl.addLayout(wform)
        self.custom_note = label("", "muted", wrap=True)
        wl.addWidget(self.custom_note)
        self.body.addWidget(write_card)

        pen_card, pl = card()
        pl.addLayout(section_title("Penetration testing authorization", "target"))
        pl.addWidget(banner("Only test systems you own or have written permission to test. Probing systems without "
                            "authorization is illegal in most jurisdictions.", warn=True))
        self.authorized = QCheckBox("I confirm I am authorized to perform security testing against the target above")
        self.authorized.toggled.connect(lambda _: self._sync())
        pl.addWidget(self.authorized)
        self.zap = QCheckBox("Also run the OWASP ZAP baseline scan (needs Docker and a locally pulled ZAP image)")
        pl.addWidget(self.zap)
        self.body.addWidget(pen_card)

        opt_card, ol = card()
        ol.addLayout(section_title("Execution options", "sliders"))
        self.use_docker = QCheckBox("Run the project's unit tests in an isolated Docker container (no network, CPU/memory limits)")
        self.use_docker.setChecked(True)
        self.net_install = QCheckBox("Allow network access while the container installs dependencies (tests still run offline)")
        self.net_install.setChecked(True)
        self.online = QCheckBox("Look up dependency versions in the public OSV.dev vulnerability database "
                                "(sends package names and versions only)")
        self.online.setChecked(True)
        for w in (self.use_docker, self.net_install, self.online):
            ol.addWidget(w)
        perf = QHBoxLayout()
        self.users = QSpinBox()
        self.users.setRange(1, 200)
        self.users.setValue(10)
        self.duration = QSpinBox()
        self.duration.setRange(3, 120)
        self.duration.setValue(10)
        self.duration.setSuffix(" s")
        perf.addWidget(label("Performance test: concurrent users", "muted"))
        perf.addWidget(self.users)
        perf.addSpacing(18)
        perf.addWidget(label("duration", "muted"))
        perf.addWidget(self.duration)
        perf.addStretch(1)
        ol.addLayout(perf)
        self.body.addWidget(opt_card)

        actions = QHBoxLayout()
        self.hint = label("", "muted", wrap=True)
        actions.addWidget(self.hint, 1)
        self.selected_btn = QPushButton("Run selected modules")
        set_icon(self.selected_btn, "play")
        self.selected_btn.clicked.connect(lambda: self._start(False))
        self.full_btn = QPushButton("Run complete assessment")
        self.full_btn.setObjectName("primary")
        set_icon(self.full_btn, "play")
        self.full_btn.clicked.connect(lambda: self._start(True))
        actions.addWidget(self.selected_btn)
        actions.addWidget(self.full_btn)
        self.body.addLayout(actions)
        self.body.addStretch(1)
        self.url.textChanged.connect(lambda _: self._sync())
        self._sync()

    # ------------------------------------------------------------------
    def _set_all(self, state: bool) -> None:
        for box in self.boxes.values():
            box.setChecked(state)

    def _static_only(self) -> None:
        for engine in self.engines:
            self.boxes[engine.id].setChecked(not engine.needs_target)

    def refresh(self) -> None:
        self._sync()

    def _sync(self) -> None:
        ready = self.main.project is not None and not self.main.is_busy()
        chosen = [e for e in self.engines if self.boxes[e.id].isChecked()]
        self.selected_btn.setEnabled(ready and bool(chosen))
        self.full_btn.setEnabled(ready)
        self.zap.setEnabled(self.authorized.isChecked())
        notes = []
        if self.main.project is None:
            notes.append("Select a project first.")
        elif not self.url.text().strip():
            live = [e.name for e in chosen if e.needs_target]
            if live:
                notes.append("No base URL: " + ", ".join(live) + " will be reported as Not Tested.")
        if self.boxes["penetration"].isChecked() and not self.authorized.isChecked():
            notes.append("Penetration testing stays disabled until you confirm authorization.")
        writes = [e.name for e in chosen if e.id in ("crud", "workflow", "consistency")]
        if writes and not self.allow_writes.isChecked():
            notes.append("Write tests (" + ", ".join(writes) + ") need the test-environment confirmation.")
        n_api = sum(1 for r in self.main.api_requests if r.include_in_assessment)
        n_code = sum(1 for t in self.main.custom_tests if t.valid and t.include)
        self.custom_note.setText(f"Custom tests in the next run: {n_api} API check(s) from the API Client and "
                                 f"{n_code} validated test file(s).")
        self.hint.setText("  ".join(notes))
        self.hint.setStyleSheet(f"color: {theme.AMBER};" if notes else "")

    def _start(self, complete: bool) -> None:
        url = self.url.text().strip()
        if url:
            ok, message = validate_url(url)
            if not ok:
                QMessageBox.warning(self, "Base URL", message)
                return
        engines = [e.id for e in self.engines if complete or self.boxes[e.id].isChecked()]
        if "penetration" in engines and self.authorized.isChecked() and url:
            answer = QMessageBox.question(
                self, "Confirm authorized penetration test",
                f"Security probes will be sent to:\n\n{url}\n\nConfirm that you own this system or have explicit "
                "permission to test it.", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return
        if self.allow_writes.isChecked() and url and any(e in engines for e in ("crud", "workflow", "consistency")):
            answer = QMessageBox.question(
                self, "Confirm test environment",
                f"CRUD, workflow and data consistency tests will create, change and delete test records on:\n\n{url}\n\n"
                "Confirm this is a test environment and not production.", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return
        api_page = self.main.pages.get("api")
        custom_page = self.main.pages.get("custom")
        login = self.login_path.text().strip()
        config = RunConfig(
            engines=engines, target_url=url, verify_tls=self.verify_tls.isChecked(),
            db_url=self.db_url.text().strip(), pentest_authorized=self.authorized.isChecked(),
            auth_login_path=("/" + login.lstrip("/")) if login and not login.startswith("http") else login,
            auth_username=self.username.text().strip(), auth_password=self.password.text(),
            auth_token=self.token.text().strip(), perf_users=self.users.value(), perf_duration=self.duration.value(),
            use_docker=self.use_docker.isChecked(), allow_network_install=self.net_install.isChecked(),
            online_lookup=self.online.isChecked(), run_zap=self.zap.isChecked() and self.authorized.isChecked(),
            allow_writes=self.allow_writes.isChecked(), low_username=self.low_user.text().strip(),
            low_password=self.low_pass.text(), expired_token=self.expired.text().strip(),
            custom_api=[r for r in (api_page.included() if api_page else [])],
            custom_code=custom_page.collect() if custom_page else [],
            custom_env=dict(self.main.api_env),
        )
        self.main.start_assessment(config)

    def clear_secrets(self) -> None:
        for field in (self.password, self.token, self.db_url, self.username, self.low_user, self.low_pass, self.expired):
            field.clear()
