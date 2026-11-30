"""B. Project Selection - directory, ZIP archive or authorized Git repository."""
from __future__ import annotations

from PyQt5.QtWidgets import (QCheckBox, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView, QLineEdit, QMessageBox,
                             QProgressBar, QPushButton, QTableWidget)

from core.models import LAYERS
from ui import theme
from ui.widgets import Page, banner, card, cell, label, section_title, set_icon
from utils.validators import validate_git_source, validate_project_dir, validate_zip


class ProjectSelectionPage(Page):
    def __init__(self, main) -> None:
        super().__init__("Project Selection", "Choose the backend project to assess. COOPER QA works on a temporary "
                                               "copy; your original files are never modified.")
        self.main = main

        source_card, sl = card()
        sl.addLayout(section_title("Source", "folder"))
        row = QHBoxLayout()
        self.dir_btn = QPushButton("Browse project folder...")
        self.dir_btn.setObjectName("primary")
        set_icon(self.dir_btn, "folder_open")
        self.dir_btn.clicked.connect(self._pick_dir)
        self.zip_btn = QPushButton("Select ZIP archive...")
        set_icon(self.zip_btn, "archive")
        self.zip_btn.clicked.connect(self._pick_zip)
        row.addWidget(self.dir_btn)
        row.addWidget(self.zip_btn)
        row.addStretch(1)
        sl.addLayout(row)

        sl.addLayout(section_title("Git repository", "git"))
        sl.addWidget(label("Cloned with the Git installed on this computer, using its existing credentials. "
                           "Only a shallow copy is fetched, into the temporary workspace.", "muted", wrap=True))
        git_row = QHBoxLayout()
        self.git_edit = QLineEdit()
        self.git_edit.setPlaceholderText("https://host/owner/repository.git  or  C:\\path\\to\\local\\repository")
        self.git_btn = QPushButton("Clone repository")
        set_icon(self.git_btn, "git")
        self.git_btn.clicked.connect(self._clone)
        git_row.addWidget(self.git_edit, 1)
        git_row.addWidget(self.git_btn)
        sl.addLayout(git_row)
        self.git_auth = QCheckBox("I am authorized to access and test this repository")
        self.git_auth.toggled.connect(lambda _: self._sync())
        self.git_edit.textChanged.connect(lambda _: self._sync())
        sl.addWidget(self.git_auth)

        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setTextVisible(False)
        self.busy.hide()
        self.status = label("", "muted", wrap=True)
        sl.addWidget(self.busy)
        sl.addWidget(self.status)
        self.body.addWidget(source_card)

        self.info_card, il = card()
        head = QHBoxLayout()
        head.addWidget(label("Detected project", "sectionTitle"))
        head.addStretch(1)
        self.next_btn = QPushButton("Continue to testing configuration")
        self.next_btn.setObjectName("primary")
        set_icon(self.next_btn, "arrow_right")
        self.next_btn.clicked.connect(lambda: main.go("config"))
        head.addWidget(self.next_btn)
        il.addLayout(head)
        self.framework = label("", "pageTitle")
        il.addWidget(self.framework)
        self.detection = label("", "muted", wrap=True)
        il.addWidget(self.detection)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(6)
        self.values = {}
        for i, key in enumerate(("Project directory", "Source", "Files", "Total size", "Lines of code", "File types",
                                 "Dependencies", "Configuration files", "Test files", "Endpoints found in code")):
            self.grid.addWidget(label(key, "muted"), i, 0)
            value = label("", wrap=True, selectable=True)
            self.values[key] = value
            self.grid.addWidget(value, i, 1)
        self.grid.setColumnStretch(1, 1)
        il.addLayout(self.grid)

        il.addWidget(label("Application layers", "sectionTitle"))
        self.layers = QTableWidget(0, 3)
        self.layers.setHorizontalHeaderLabels(["Layer", "Files", "Examples"])
        self.layers.verticalHeader().hide()
        self.layers.setEditTriggers(QTableWidget.NoEditTriggers)
        self.layers.setSelectionMode(QTableWidget.NoSelection)
        self.layers.setAlternatingRowColors(True)
        self.layers.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.layers.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.layers.horizontalHeader().setStretchLastSection(True)
        self.layers.setMinimumHeight(330)
        il.addWidget(self.layers)
        self.body.addWidget(self.info_card)
        self.empty = banner("No project loaded yet. Pick a folder, a ZIP archive or a Git repository above.")
        self.body.addWidget(self.empty)
        self.body.addStretch(1)
        self.refresh()
        self._sync()

    # ------------------------------------------------------------------
    def _sync(self) -> None:
        idle = not self.main.is_busy()
        self.dir_btn.setEnabled(idle)
        self.zip_btn.setEnabled(idle)
        self.git_btn.setEnabled(idle and self.git_auth.isChecked() and bool(self.git_edit.text().strip()))

    def _pick_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Select the backend project folder")
        if not path:
            return
        ok, message = validate_project_dir(path)
        if not ok:
            QMessageBox.warning(self, "Project folder", message)
            return
        self.main.load_project("dir", path)

    def _pick_zip(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select a ZIP archive of the project", "", "ZIP archives (*.zip)")
        if not path:
            return
        ok, message = validate_zip(path)
        if not ok:
            QMessageBox.warning(self, "ZIP archive", message)
            return
        self.main.load_project("zip", path)

    def _clone(self) -> None:
        source = self.git_edit.text().strip()
        ok, message = validate_git_source(source)
        if not ok:
            QMessageBox.warning(self, "Git repository", message)
            return
        self.main.load_project("git", source)

    def set_busy(self, busy: bool, text: str = "") -> None:
        self.busy.setVisible(busy)
        self.status.setText(text)
        self._sync()

    def set_status(self, text: str) -> None:
        self.status.setText(text)

    def refresh(self) -> None:
        p = self.main.project
        self.info_card.setVisible(p is not None)
        self.empty.setVisible(p is None)
        if not p:
            return
        self.framework.setText(f"{p.framework}  ·  {p.language}")
        others = ", ".join(f"{name} {conf:.0%}" for name, conf in p.ranking[1:4])
        generic = p.adapter_id == "generic"
        self.detection.setText(
            ("No specific framework was recognised, so the generic adapter is used. Every module still runs; "
             "endpoint and layer detection is less precise." if generic else
             f"Detected automatically with {p.confidence:.0%} confidence from project files, dependencies and source code.")
            + (f"  Other candidates: {others}." if others and not generic else ""))
        self.detection.setStyleSheet(f"color: {theme.AMBER if generic else theme.MUTED};")
        types = ", ".join(f"{ext} ({n})" for ext, n in p.fs.by_ext.most_common(8))
        size = p.total_size
        self.values["Project directory"].setText(f"{p.name}  (temporary working copy)")
        self.values["Source"].setText(p.origin)
        self.values["Files"].setText(f"{p.file_count:,}")
        self.values["Total size"].setText(f"{size / 1024 / 1024:.1f} MB" if size > 1024 * 1024 else f"{size / 1024:.0f} KB")
        self.values["Lines of code"].setText(f"{p.loc:,}")
        self.values["File types"].setText(types)
        self.values["Dependencies"].setText(f"{len(p.dependencies)}" + (
            "  (" + ", ".join(d.name for d in p.dependencies[:6]) + ("…" if len(p.dependencies) > 6 else "") + ")"
            if p.dependencies else ""))
        self.values["Configuration files"].setText(", ".join(p.config_files[:6]) + ("…" if len(p.config_files) > 6 else "")
                                                   if p.config_files else "none found")
        self.values["Test files"].setText(str(len(p.test_files)))
        self.values["Endpoints found in code"].setText(str(len(p.endpoints)))
        self.layers.setRowCount(len(LAYERS))
        for i, layer in enumerate(LAYERS):
            files = p.layers.get(layer, [])
            self.layers.setItem(i, 0, cell(layer.capitalize()))
            self.layers.setItem(i, 1, cell(str(len(files))))
            self.layers.setItem(i, 2, cell(", ".join(f.rsplit("/", 1)[-1] for f in files[:5]) + ("…" if len(files) > 5 else ""), True))
        self.layers.resizeRowsToContents()
