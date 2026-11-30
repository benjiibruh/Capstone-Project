"""I keep the interface responsive while file work runs in the background."""
import json
import os
from dataclasses import replace
from pathlib import Path
from threading import Event
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QLineEdit,
    QFileDialog,
    QCheckBox,
    QTableWidget,
    QTableWidgetItem,
    QMessageBox,
    QInputDialog,
    QTabWidget,
    QToolButton,
    QStyle,
    QHeaderView,
    QDialog,
    QFormLayout,
    QScrollArea,
    QTextEdit,
    QDialogButtonBox,
)
from .guidance import InfoButton, EditDialog, ConfirmDialog, WrappedPathDelegate, explain, STYLE
from .runtime import ensure_local_helper
from .services import (
    ScanService,
    ClassifierGateway,
    ApprovalService,
    ActionService,
    CATEGORIES,
    validate_name,
    contained,
)
from .storage import HistoryRepository, utc


class Signals(QObject):

    progress = Signal(str)
    result = Signal(object)
    error = Signal(str)
    finished = Signal()


class Worker(QRunnable):

    def __init__(self, function):
        super().__init__()
        self.function, self.signals = function, Signals()

    def run(self):
        try:
            self.signals.result.emit(self.function(self.signals.progress.emit))
        except Exception as exc:
            self.signals.error.emit(str(exc))
        finally:
            self.signals.finished.emit()


class MainWindow(QMainWindow):

    def __init__(self, database=None):
        super().__init__()
        self.setWindowTitle("LocalMind")
        self.resize(1280, 860)
        self.setMinimumSize(980, 700)
        self.setStyleSheet(STYLE)
        database = (
            database
            or Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
            / "localmind"
            / "localmind.sqlite3"
        )
        self.repo = HistoryRepository(database)
        self.approval = ApprovalService(self.repo)
        self.actions = ActionService(self.repo, self.approval)
        self.actions.recover()
        self.items, self.workers, self.busy = [], [], False
        self.cancel = Event()
        self.root = ""
        self.ai_error = ""
        self.tabs = QTabWidget()
        shell = QWidget()
        columns = QHBoxLayout(shell)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(0)
        sidebar = QWidget()
        self.sidebar = sidebar
        sidebar.setObjectName("sidebar")
        navigation = QVBoxLayout(sidebar)
        navigation.setContentsMargins(6, 12, 6, 8)
        navigation.setSpacing(4)
        self.nav_buttons = []
        for index, (label, icon) in enumerate(
            (
                ("&Organize files", QStyle.StandardPixmap.SP_DirIcon),
                ("&History", QStyle.StandardPixmap.SP_FileDialogDetailedView),
                ("&Settings", QStyle.StandardPixmap.SP_FileDialogContentsView),
            )
        ):
            button = QToolButton()
            button.setText(label)
            button.setAccessibleName(label.replace("&", ""))
            button.setToolTip(button.accessibleName())
            button.setIcon(self.style().standardIcon(icon))
            button.setObjectName("navigation")
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.clicked.connect(
                lambda checked, page=index: self.tabs.setCurrentIndex(page)
            )
            navigation.addWidget(button)
            self.nav_buttons.append(button)
        navigation.addStretch()
        columns.addWidget(sidebar)
        columns.addWidget(self.tabs, 1)
        self.tabs.tabBar().hide()
        self.tabs.currentChanged.connect(
            lambda page: self.nav_buttons[page].setChecked(True)
        )
        self.setCentralWidget(shell)
        home, history, settings = QWidget(), QWidget(), QWidget()
        self.tabs.addTab(home, "&Organize files")
        self.tabs.addTab(history, "&History")
        settings_scroll = QScrollArea()
        settings_scroll.setWidgetResizable(True)
        settings_scroll.setWidget(settings)
        settings_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.tabs.addTab(settings_scroll, "&Settings")
        layout = QVBoxLayout(home)
        layout.setSpacing(12)
        title_row = QHBoxLayout()
        title = QLabel("Organize your files")
        title.setObjectName("pageTitle")
        title_row.addWidget(title)
        title_row.addStretch()
        title_row.addWidget(
            InfoButton(
                "How LocalMind works",
                "1. Choose a folder. 2. Find suggestions. 3. Review and select the files you want to organize. "
                "4. Approve their exact new locations. Scanning does not move files. "
                "Your files are analyzed on this computer. Images use names and file details, not image recognition.",
            )
        )
        layout.addLayout(title_row)
        intro = QLabel(
            "Choose a folder, review the suggestions, and approve only the changes you want."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.next_step = QLabel()
        self.next_step.setObjectName("nextStep")
        self.next_step.setWordWrap(True)
        self.next_step.setAccessibleName("What to do next")
        layout.addWidget(self.next_step)
        heading = QLabel("1. Choose the folder to organize")
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)
        row = QHBoxLayout()
        self.folder = QLabel("No folder chosen yet")
        self.folder.setWordWrap(True)
        self.folder.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.folder.setAccessibleName("Selected folder")
        self.browse = QPushButton("&Choose folder")
        self.browse.clicked.connect(self.choose)
        row.addWidget(self.folder, 1)
        row.addWidget(self.browse)
        explain(
            row,
            self.browse,
            "Choose a folder",
            "Choose the folder containing the files you want to organize. LocalMind only works inside this folder. "
            "Start with a copy of a few files if you want to try it out first.",
        )
        layout.addLayout(row)
        self.recursive = QCheckBox("Include &subfolders")
        self.recursive.setChecked(True)
        recursive_row = QHBoxLayout()
        recursive_row.addWidget(self.recursive)
        explain(
            recursive_row,
            self.recursive,
            "Include subfolders",
            "Also look inside folders within your chosen folder. Uncheck this to look only at files directly inside the chosen folder.",
        )
        recursive_row.addStretch()
        layout.addLayout(recursive_row)
        row = QHBoxLayout()
        self.scan = QPushButton("2. &Find suggestions")
        self.scan.setObjectName("primaryButton")
        self.scan.clicked.connect(self.start_scan)
        self.cancel_button = QPushButton("Stop processing")
        self.cancel_button.clicked.connect(self.cancel_work)
        row.addWidget(self.scan)
        row.addWidget(self.cancel_button)
        explain(
            row,
            self.scan,
            "Find suggestions",
            "Read supported documents and image file details, then ask the local AI for a category and folder. "
            "Nothing is moved or renamed during this step. The first use may take a little longer while the AI loads.",
        )
        explain(
            row,
            self.cancel_button,
            "Stop processing",
            "Stop looking at more files, or stop the remaining approved changes. The current read or file change finishes safely first. "
            "Already completed changes stay in History.",
        )
        layout.addLayout(row)
        self.status = QLabel("Choose a folder. All recommendations start unselected.")
        self.status.setWordWrap(True)
        self.status.setAccessibleName("Processing status")
        layout.addWidget(self.status)
        self.ai_notice = QLabel("Local AI will start automatically. Course filename rules also work offline.")
        self.ai_notice.setWordWrap(True)
        self.ai_notice.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.ai_notice)
        self.review_table = self.table(
            [
                "Apply?",
                "Current location",
                "Category / suggested by",
                "Proposed location",
                "Explanation",
            ]
        )
        review_heading = QHBoxLayout()
        review_label = QLabel("3. Review your suggestions")
        review_label.setObjectName("sectionTitle")
        review_heading.addWidget(review_label)
        review_heading.addWidget(
            InfoButton(
                "Review suggestions",
                "Click a row to inspect, edit or dismiss it. Tick its Apply? box only if you want that change. "
                "Local AI means the model suggested it; Simple rule means the optional fallback was used; Needs your review means analysis was incomplete. "
                "Course filenames can also use a simple rule. A suggestion can be wrong. "
                "Both full paths wrap in the list; drag a column edge to give it more room.",
            )
        )
        review_heading.addStretch()
        self.selection_count = QLabel("No files selected")
        review_heading.addWidget(self.selection_count)
        layout.addLayout(review_heading)
        self.empty_review = QLabel(
            "Your suggestions will appear here.\nChoose a folder above, then select Find suggestions."
        )
        self.empty_review.setObjectName("emptyState")
        self.empty_review.setWordWrap(True)
        layout.addWidget(self.empty_review)
        layout.addWidget(self.review_table)
        layout.setStretchFactor(self.review_table, 1)
        layout.setStretchFactor(self.empty_review, 1)
        row = QHBoxLayout()
        self.edit_button = QPushButton("&Edit suggestion")
        self.edit_button.clicked.connect(self.edit)
        self.reject_button = QPushButton("&Dismiss suggestion")
        self.reject_button.clicked.connect(self.reject)
        self.execute_button = QPushButton("4. &Review selected changes")
        self.execute_button.setObjectName("primaryButton")
        self.execute_button.clicked.connect(self.confirm)
        for button in [self.edit_button, self.reject_button, self.execute_button]:
            row.addWidget(button)
        explain(
            row,
            self.edit_button,
            "Edit a suggestion",
            "Select a row, then change its category, destination folder or filename. The original extension must stay the same. "
            "Editing only changes the suggestion and clears any previous approval.",
        )
        explain(
            row,
            self.reject_button,
            "Dismiss a suggestion",
            "Remove the selected suggestion from this review. The actual file is not deleted, moved or renamed.",
        )
        explain(
            row,
            self.execute_button,
            "Approve selected changes",
            "Open a final review of the checked files and their full current and new locations. "
            "No files change until you explicitly approve them in that window.",
        )
        layout.addLayout(row)
        hl = QVBoxLayout(history)
        history_title = QLabel("Your file change history")
        history_title.setObjectName("pageTitle")
        hl.addWidget(history_title)
        history_intro = QLabel(
            "See what happened, view the details, or undo an eligible move. History stays here after you close LocalMind."
        )
        history_intro.setWordWrap(True)
        hl.addWidget(history_intro)
        self.recovery_notice = QLabel(
            "Some changes need your attention before more files can be moved. Select the action, inspect both file locations, then record what you found."
        )
        self.recovery_notice.setWordWrap(True)
        self.recovery_notice.setObjectName("nextStep")
        hl.addWidget(self.recovery_notice)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter history by path, status, or error")
        self.filter.setAccessibleName("History filter")
        self.filter.textChanged.connect(self.refresh)
        filter_row = QHBoxLayout()
        filter_row.addWidget(self.filter)
        explain(
            filter_row,
            self.filter,
            "Search history",
            "Type part of a filename, folder, date, result or error to find matching actions. Clear this box to see all actions again.",
        )
        hl.addLayout(filter_row)
        self.history_table = self.table(
            ["ID", "Status", "Source", "Destination", "Error", "Review outcome"]
        )
        self.empty_history = QLabel(
            "No file changes yet. Approved moves and renames will appear here."
        )
        self.empty_history.setObjectName("emptyState")
        self.empty_history.setWordWrap(True)
        hl.addWidget(self.empty_history)
        hl.addWidget(self.history_table)
        hl.setStretchFactor(self.history_table, 1)
        hl.setStretchFactor(self.empty_history, 1)
        self.history_hint = QLabel(
            "Select a change to see its details or check whether undo is available."
        )
        self.history_hint.setWordWrap(True)
        hl.addWidget(self.history_hint)
        row = QHBoxLayout()
        self.history_buttons = {}
        for title, call in [
            ("&Refresh", self.refresh),
            ("&Action details", self.details),
            ("&Undo this move", self.undo),
            ("Record what I &found", self.record_review),
        ]:
            button = QPushButton(title)
            button.clicked.connect(call)
            row.addWidget(button)
            descriptions = {
                self.refresh: (
                    "Refresh history",
                    "Reload the list of saved actions and outcomes.",
                ),
                self.details: (
                    "Action details",
                    "See the complete paths, time, result, integrity checks and any undo or recovery notes for the selected action.",
                ),
                self.undo: (
                    "Undo a move",
                    "Move a successfully moved file back to its original folder and name. The file must be unchanged and its original location must be free. Rename-only actions cannot be undone.",
                ),
                self.record_review: (
                    "Review an interrupted or failed action",
                    "LocalMind will not repeat an interrupted operation. Inspect the saved current and new locations outside the app, then record where the file is and what happened. Recording a review does not repair or move the file, and does not enable undo for a failed action.",
                ),
            }
            help_title, description = descriptions[call]
            explain(row, button, help_title, description)
            self.history_buttons[call.__name__] = button
        hl.addLayout(row)
        sl = QVBoxLayout(settings)
        settings_title = QLabel("Your preferences")
        settings_title.setObjectName("pageTitle")
        sl.addWidget(settings_title)
        settings_intro = QLabel(
            "The defaults work for most people. Your files are analyzed on this computer. Saving settings clears old suggestions so they can be checked again."
        )
        settings_intro.setWordWrap(True)
        sl.addWidget(settings_intro)
        label = QLabel("Local AI model")
        self.model = QLineEdit(self.setting("model", "qwen2.5:1.5b"))
        label.setBuddy(self.model)
        sl.addWidget(label)
        model_row = QHBoxLayout()
        model_row.addWidget(self.model)
        explain(
            model_row,
            self.model,
            "Local AI model",
            "This is the name of the AI model installed in Ollama, the helper that runs on your computer. "
            "Keep qwen2.5:1.5b unless you have installed a different local model. Files are not sent to an online AI service.",
        )
        sl.addLayout(model_row)
        self.fallback = QCheckBox("Use simple rules if the local AI is unavailable")
        self.fallback.setChecked(self.setting("fallback", "false") == "true")
        fallback_row = QHBoxLayout()
        fallback_row.addWidget(self.fallback)
        explain(
            fallback_row,
            self.fallback,
            "Simple-rule fallback",
            "If analysis fails, a basic rule places image files in Photos and other supported files in Other. "
            "These suggestions are marked Simple rule, not Local AI. You still review and approve changes.",
        )
        fallback_row.addStretch()
        sl.addLayout(fallback_row)
        folders_heading = QHBoxLayout()
        folders_heading.addWidget(QLabel("Folders for each category"))
        folders_heading.addWidget(
            InfoButton(
                "Category folders",
                "Enter a folder name for each category. These folders stay inside whichever folder you choose to organize. "
                "For example, School creates or uses a School folder there. You may use a subfolder such as Documents/School. "
                "Folders are only created when you approve a file move.",
            )
        )
        folders_heading.addStretch()
        sl.addLayout(folders_heading)
        self.mappings = QLineEdit(
            self.setting("mappings", json.dumps({c: c for c in CATEGORIES}))
        )
        self.mappings.setAccessibleName("Category folder mappings")
        self.mappings.hide()
        mapping_values = json.loads(self.mappings.text())
        self.mapping_fields = {}
        form = QFormLayout()
        for category in CATEGORIES:
            field = QLineEdit(mapping_values[category])
            field.setAccessibleName(f"{category} destination folder")
            field.setToolTip(f"Folder inside the chosen folder for {category} files.")
            self.mapping_fields[category] = field
            form.addRow(category + ":", field)
        sl.addLayout(form)
        save = QPushButton("&Save settings")
        save.clicked.connect(self.save_settings)
        save_row = QHBoxLayout()
        save_row.addWidget(save)
        explain(
            save_row,
            save,
            "Save settings",
            "Save your model, rule fallback and category folders. Existing suggestions and approvals are cleared. "
            "Already completed file changes are not affected.",
        )
        save_row.addStretch()
        sl.addLayout(save_row)
        health = QPushButton("&Start / retry local AI")
        health.clicked.connect(self.health)
        health_row = QHBoxLayout()
        health_row.addWidget(health)
        explain(
            health_row,
            health,
            "Check local AI",
            "Check that Ollama is running and the selected model is installed, then load the model. "
            "The first load can take a minute or more. This does not scan or change your files.",
        )
        setup = QPushButton("First-time setup help")
        setup.clicked.connect(self.setup_help)
        health_row.addWidget(setup)
        health_row.addStretch()
        sl.addLayout(health_row)
        self.model_status = QLabel(
            "Ready to check your local AI. If this is your first use, open First-time setup help."
        )
        self.model_status.setWordWrap(True)
        self.model_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        sl.addWidget(self.model_status)
        sl.addStretch()
        self.review_table.itemChanged.connect(self.update_controls)
        self.review_table.itemSelectionChanged.connect(self.update_controls)
        self.history_table.itemSelectionChanged.connect(self.update_history_controls)
        self.refresh()
        self.update_controls()
        self.review_table.setColumnWidth(2, 170)
        self.review_table.setColumnWidth(4, 200)
        for table, columns in [(self.review_table, (1, 3)), (self.history_table, (2, 3))]:
            for column in columns:
                table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        self.history_table.setColumnWidth(1, 145)
        self.history_table.setColumnWidth(4, 110)
        self.history_table.setColumnWidth(5, 160)

    @staticmethod
    def table(headers):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Interactive
        )
        for i in range(len(headers)):
            table.setColumnWidth(i, 240 if i else 70)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(42)
        table.setWordWrap(True)
        table.setTextElideMode(Qt.TextElideMode.ElideNone)
        delegate = WrappedPathDelegate(table)
        for column in range(1, len(headers)):
            table.setItemDelegateForColumn(column, delegate)
        table.horizontalHeader().sectionResized.connect(lambda: table.resizeRowsToContents())
        return table

    def setting(self, key, default):
        rows = self.repo.rows(
            "SELECT setting_value FROM app_setting WHERE setting_key=?", (key,)
        )
        return rows[0]["setting_value"] if rows else default

    def update_controls(self):
        blocked = self.repo.blocked() or self.actions.persistence_failed
        self.scan.setEnabled(bool(self.root) and not self.busy)
        self.browse.setEnabled(not self.busy)
        self.execute_button.setEnabled(
            bool(self.selected_items()) and all(item.valid for item in self.selected_items())
            and not self.busy and not blocked
        )
        has_row = self.review_table.currentRow() >= 0 and bool(self.items)
        self.edit_button.setEnabled(has_row and not self.busy)
        self.reject_button.setEnabled(has_row and not self.busy)
        self.cancel_button.setEnabled(self.busy and not self.cancel.is_set())
        self.recursive.setEnabled(not self.busy)
        self.tabs.setTabEnabled(2, not self.busy)
        self.nav_buttons[2].setEnabled(not self.busy)
        self.update_history_controls()
        count = len(self.selected_items())
        self.selection_count.setText(
            f"{count} file(s) selected" if count else "No files selected"
        )
        self.empty_review.setVisible(not self.items)
        self.review_table.setVisible(bool(self.items))
        self.recovery_notice.setVisible(blocked)
        if blocked:
            guidance = "Your attention is needed: open History and record the outcome of the flagged change before moving more files."
        elif self.busy:
            guidance = "Working on your files. You can use Stop processing to safely stop further work."
        elif not self.root:
            guidance = "Start here: choose the folder you want to organize. Your files stay unchanged while you review suggestions."
        elif not self.items:
            guidance = "Next: select Find suggestions to look for ways to organize the files in your chosen folder."
        elif count and any(not item.valid for item in self.selected_items()):
            guidance = "Some checked files need your review. Select each one and use Edit suggestion to choose its category and destination."
        elif count:
            guidance = f"Next: review the {count} checked file(s), then select Review selected changes. Nothing moves until you approve the final list."
        else:
            guidance = "Next: click a suggestion to edit or dismiss it. Tick Apply? beside the suggestions you want to use."
        self.next_step.setText(guidance)
        if blocked:
            self.status.setText(
                "Files need a safety review. Open History, select the flagged action and record what you found."
            )

    def selected_items(self):
        return [
            item
            for row, item in enumerate(self.items)
            if self.review_table.item(row, 0) is not None
            and self.review_table.item(row, 0).checkState() == Qt.CheckState.Checked
        ]

    def update_history_controls(self):
        row = self.current_history() if hasattr(self, "history_rows") else None
        if not hasattr(self, "history_buttons"):
            return
        self.history_buttons["details"].setEnabled(bool(row))
        eligible = bool(
            row
            and row["status"] == "Succeeded"
            and not row["undo_of_action_id"]
            and Path(row["source_path"]).parent != Path(row["destination_path"]).parent
        )
        self.history_buttons["undo"].setEnabled(
            eligible
            and not self.busy
            and not self.repo.blocked()
            and not self.actions.persistence_failed
        )
        needs_review = bool(
            row
            and row["status"] in ("IntegrityFailure", "RecoveryUnresolved")
            and not row["reviewed_utc"]
        )
        self.history_buttons["record_review"].setEnabled(needs_review and not self.busy)
        if not row:
            message = (
                "Select a change to see its details or check whether undo is available."
            )
        elif needs_review:
            message = "This change needs your review. Inspect both saved locations, then select Record what I found."
        elif eligible:
            message = "This move may be undone. LocalMind checks that the file is unchanged and its original location is free before restoring it."
        elif row["reviewed_utc"]:
            message = "Your review has been recorded. Failed or interrupted actions are not replayed and cannot be undone here."
        else:
            message = "Undo is unavailable for this action. Only completed moves and moves with a rename support undo."
        self.history_hint.setText(message)

    def setup_help(self):
        QMessageBox.information(
            self,
            "Set up your local AI",
            "LocalMind uses Ollama, a free helper that runs the AI on your own computer.\n\n"
            "1. If the supplied portable runtime is available, LocalMind starts it automatically. Select Start / retry local AI to reconnect.\n"
            "2. Otherwise, install Ollama from https://ollama.com/download/windows. Download the model once by running:\n"
            "ollama pull qwen2.5:1.5b\n\n"
            "3. Keep the default model name here and select Check local AI.\n"
            "4. Return to Organize files and choose your folder.\n\n"
            "Downloads need an internet connection during setup. File analysis stays on this computer. "
            "If you prefer, enable the clearly labeled simple-rule fallback in Settings.",
        )

    def show_error(self, message):
        lower = message.lower()
        if any(
            term in lower
            for term in [
                "10061",
                "connection",
                "urlopen",
                "timed out",
                "install the local model",
            ]
        ):
            text = (
                "LocalMind could not finish connecting to the local AI. Open Settings, read First-time setup help, "
                "then select Check local AI. Make sure the local helper is running. No file changes are approved automatically."
            )
        else:
            text = message
        box = QMessageBox(self)
        box.setWindowTitle("Something needs your attention")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(text)
        if text != message:
            box.setDetailedText(message)
        box.exec()

    def run_job(self, function, callback):
        if self.busy:
            return
        self.busy = True
        self.cancel.clear()
        self.update_controls()
        worker = Worker(function)
        self.workers.append(worker)
        worker.signals.progress.connect(self.status.setText)
        outcome = []
        worker.signals.result.connect(outcome.append)
        worker.signals.error.connect(self.show_error)

        def finish():
            self.busy = False
            self.workers.remove(worker)
            self.refresh()
            self.update_controls()
            if outcome:
                callback(outcome[0])

        worker.signals.finished.connect(finish)
        QThreadPool.globalInstance().start(worker)

    def choose(self):
        root = QFileDialog.getExistingDirectory(self, "Choose a local folder")
        if root:
            if root.startswith("//") or root.startswith("\\\\"):
                QMessageBox.warning(self, "Folder", "Network folders are unsupported.")
                return
            self.root = root
            self.folder.setText(root)
            self.items = []
            self.approval.invalidate()
            self.show_items()
            self.update_controls()

    def start_scan(self):
        gateway = ClassifierGateway(self.setting("model", "qwen2.5:1.5b"))
        recursive = self.recursive.isChecked()
        fallback = self.setting("fallback", "false") == "true"
        mappings = json.loads(
            self.setting("mappings", json.dumps({c: c for c in CATEGORIES}))
        )
        service = ScanService(self.repo, gateway)
        root = self.root
        self.approval.invalidate()

        def done(items):
            self.items = items
            self.show_items()
            self.status.setText(
                f"{len(items)} recommendations. "
                + (
                    "Scan cancelled; results are partial."
                    if self.cancel.is_set()
                    else "Review before approval."
                )
            )

        def analyze(progress):
            ai_error = ""
            try:
                if not ensure_local_helper(progress, self.cancel):
                    return [], "Scan cancelled."
                progress("Loading local model; startup is measured separately…")
                if not self.cancel.is_set():
                    progress(gateway.warm())
            except Exception as exc:
                ai_error = str(exc)
                progress("Local AI unavailable. Finding course filename suggestions and files for manual review…")
            # I check startup once so offline scans do not wait on every file.
            class Unavailable:
                def classify(self, *args):
                    raise RuntimeError("Local AI unavailable")
            scan_service = service if not ai_error else ScanService(self.repo, Unavailable())
            return scan_service.scan(root, recursive, self.cancel, progress, fallback, mappings), ai_error

        def scanned(result):
            items, ai_error = result
            self.set_ai_status(ai_error)
            done(items)

        self.run_job(analyze, scanned)

    def cancel_work(self):
        self.cancel.set()
        self.status.setText(
            "Cancellation requested. Current read/request or file operation will finish safely."
        )
        self.update_controls()

    def show_items(self):
        self.review_table.blockSignals(True)
        self.review_table.clearSelection()
        self.review_table.setCurrentCell(-1, -1)
        self.review_table.setRowCount(len(self.items))
        for row, item in enumerate(self.items):
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            check.setCheckState(Qt.CheckState.Unchecked)
            self.review_table.setItem(row, 0, check)
            for col, value in enumerate(
                [
                    item.source,
                    f"{item.category} / "
                    + {
                        "Model": "Local AI",
                        "Rule": "Simple rule",
                        "Unknown": "Needs your review",
                    }.get(item.method, item.method),
                    item.destination,
                    item.reason,
                ],
                1,
            ):
                cell = QTableWidgetItem(value)
                cell.setToolTip(value)
                self.review_table.setItem(row, col, cell)
        self.review_table.blockSignals(False)
        self.review_table.resizeRowsToContents()
        self.update_controls()

    def edit(self):
        row = self.review_table.currentRow()
        if row < 0:
            return
        item = self.items[row]
        dialog = EditDialog(item, CATEGORIES, self.root, self)
        while dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                validate_name(dialog.filename.text())
                dest = contained(self.root, dialog.destination())
                if dest.suffix.lower() != Path(item.source).suffix.lower():
                    raise ValueError(
                        "Keep the original file extension so the file can still open normally."
                    )
                category = dialog.category.currentText()
                edited = replace(
                    item,
                    destination=str(dest),
                    category=category,
                    valid=True,
                    reason="Suggestion reviewed and edited by you.",
                )
                self.approval.validate(self.root, edited)
                self.repo.execute(
                    "UPDATE proposal SET destination=?,category=?,validation_status=? WHERE file_id=?",
                    (str(dest), category, "Valid", item.file_id),
                )
                self.items[row] = edited
                self.approval.invalidate()
                self.show_items()
                self.review_table.selectRow(row)
                self.review_table.item(row, 0).setCheckState(Qt.CheckState.Checked)
                self.status.setText(
                    "Suggestion updated and selected. Review selected changes to approve its exact paths."
                )
                return
            except Exception as exc:
                QMessageBox.warning(self, "Check this suggestion", str(exc))

    def reject(self):
        row = self.review_table.currentRow()
        if row >= 0:
            item = self.items.pop(row)
            self.repo.execute(
                "UPDATE proposal SET validation_status='Rejected' WHERE file_id=?",
                (item.file_id,),
            )
            self.approval.invalidate()
            self.show_items()
            self.update_controls()
            self.status.setText(
                "Suggestion dismissed. The original file has not changed."
            )

    def confirm(self):
        selected = self.selected_items()
        if not selected:
            QMessageBox.information(self, "Approval", "Select recommendations first.")
            return
        if self.busy or self.repo.blocked() or any(not item.valid for item in selected):
            return
        # I check the selected files before asking for final approval.
        self.run_job(
            lambda progress: self.validate_selection(selected),
            lambda items: self.confirm_validated(items),
        )

    def validate_selection(self, selected):
        destinations = []
        for item in selected:
            if self.cancel.is_set():
                return ()
            _, dest = self.approval.validate(self.root, item)
            destinations.append(str(dest).casefold())
        if len(set(destinations)) != len(destinations):
            raise ValueError("Two selected files have the same destination. Edit a suggestion before approval.")
        return tuple(selected)

    def confirm_validated(self, selected):
        if self.cancel.is_set() or not selected:
            self.status.setText("Review cancelled. Your suggestions and files are unchanged.")
            return
        box = ConfirmDialog(selected, self)
        if box.exec() != QDialog.DialogCode.Accepted:
            return

        # I keep the reviewed selection fixed while the worker checks it.
        def execute(progress):
            batch = self.approval.approve(self.root, selected)
            return self.actions.execute(batch, self.cancel, progress)

        def done(results):
            self.items = []
            self.show_items()
            succeeded = sum(status == "Succeeded" for _, status in results)
            needs_attention = len(results) - succeeded
            self.status.setText(
                f"Finished: {succeeded} file change(s) completed; {needs_attention} need attention. "
                "Open History to see the results. Any unstarted changes were left alone."
            )

        self.run_job(execute, done)

    def refresh(self):
        query = self.filter.text().casefold() if hasattr(self, "filter") else ""
        self.history_rows = [
            r for r in self.repo.history() if query in str(r).casefold()
        ]
        self.history_table.setRowCount(len(self.history_rows))
        self.empty_history.setText(
            "No matching actions. Try a different search or clear the search box."
            if query
            else "No file changes yet. Approved moves and renames will appear here."
        )
        self.empty_history.setVisible(not self.history_rows)
        self.history_table.setVisible(bool(self.history_rows))
        for i, row in enumerate(self.history_rows):
            for col, key in enumerate(
                [
                    "action_id",
                    "status",
                    "source_path",
                    "destination_path",
                    "error_code",
                    "review_note",
                ]
            ):
                value = str(row[key] or "")
                if key == "status":
                    value = {
                        "Succeeded": "Completed",
                        "Failed": "Could not complete",
                        "Skipped": "Skipped",
                        "IntegrityFailure": "File check failed",
                        "RecoveryUnresolved": "Needs review (Reconcile)",
                        "Pending": "In progress",
                        "Undone": "Moved back",
                    }.get(value, value)
                    if row.get("reviewed_utc") and row["status"] in (
                        "IntegrityFailure",
                        "RecoveryUnresolved",
                    ):
                        value += " — review recorded"
                cell = QTableWidgetItem(value)
                cell.setToolTip(value)
                self.history_table.setItem(i, col, cell)
        self.history_table.resizeRowsToContents()
        self.update_history_controls()

    def current_history(self):
        row = self.history_table.currentRow()
        return self.history_rows[row] if 0 <= row < len(self.history_rows) else None

    def details(self):
        row = self.current_history()
        if row:
            labels = [
                ("Action number", "action_id"),
                ("Recorded time (UTC)", "created_utc"),
                ("Result", "status"),
                ("Original location", "source_path"),
                ("New location", "destination_path"),
                ("Error details", "error_code"),
                ("Undo of action", "undo_of_action_id"),
                ("Review notes", "review_note"),
                ("Review time (UTC)", "reviewed_utc"),
                ("Original fingerprint (SHA-256)", "before_sha256"),
                ("Verified fingerprint (SHA-256)", "after_sha256"),
            ]
            text = "\n\n".join(
                f'{label}:\n{row.get(key) or "Not recorded"}' for label, key in labels
            )
            text += "\n\nFile fingerprints help check that file contents stayed unchanged. History is a record of changes, not a backup of your files."
            box = QDialog(self)
            box.setWindowTitle("File change details")
            box.resize(800, 600)
            layout = QVBoxLayout(box)
            details = QTextEdit()
            details.setReadOnly(True)
            details.setPlainText(text)
            details.setAccessibleName("Complete file action details")
            layout.addWidget(details)
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            buttons.rejected.connect(box.reject)
            layout.addWidget(buttons)
            box.exec()

    def undo(self):
        row = self.current_history()
        if not row or self.busy:
            return
        answer = QMessageBox.question(
            self,
            "Undo move",
            f"Restore:\n{row['destination_path']}\nto:\n{row['source_path']}?",
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.run_job(
                lambda progress: self.actions.undo(row["action_id"]),
                lambda results: self.status.setText(
                    "Move restored to its original location. See History for the recorded result."
                    if results and results[0][1] == "Succeeded"
                    else "The move could not be restored. See History for details."
                ),
            )

    def record_review(self):
        row = self.current_history()
        if not row or self.busy:
            return
        if row["status"] not in ("IntegrityFailure", "RecoveryUnresolved"):
            return
        note, ok = QInputDialog.getMultiLineText(
            self,
            "Recovery review",
            "Inspect both paths outside LocalMind. Record observed locations and outcome:",
        )
        if ok:
            try:
                self.repo.review(row["action_id"], note)
                self.refresh()
                self.update_controls()
            except ValueError as exc:
                QMessageBox.warning(self, "Review", str(exc))

    def save_settings(self):
        try:
            ClassifierGateway(self.model.text().strip())
            mappings = {
                category: field.text().strip()
                for category, field in self.mapping_fields.items()
            }
            if set(mappings) != set(CATEGORIES):
                raise ValueError("Provide a folder for every allowed category.")
            for value in mappings.values():
                if (
                    not isinstance(value, str)
                    or not value
                    or Path(value).is_absolute()
                    or ".." in Path(value).parts
                    or ":" in value
                ):
                    raise ValueError("Mappings must stay within the selected root.")
                for part in Path(value).parts:
                    validate_name(part)
            for key, value in [
                ("model", self.model.text().strip()),
                ("fallback", str(self.fallback.isChecked()).lower()),
                ("mappings", json.dumps(mappings)),
            ]:
                self.repo.execute(
                    "INSERT INTO app_setting VALUES(?,?,?) ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value,updated_utc=excluded.updated_utc",
                    (key, value, utc()),
                )
            self.approval.invalidate()
            self.mappings.setText(json.dumps(mappings))
            self.items = []
            self.show_items()
            self.update_controls()
            self.model_status.setText("Settings saved; previous approvals cleared.")
        except Exception as exc:
            QMessageBox.warning(self, "Settings", str(exc))

    def health(self):
        model = self.model.text().strip()
        def check(progress):
            try:
                if not ensure_local_helper(progress, self.cancel):
                    return "Local AI check cancelled.", "Check cancelled."
                if self.cancel.is_set():
                    return "Local AI check cancelled.", "Check cancelled."
                progress("Loading local model; the first load can take a minute…")
                return ClassifierGateway(model).warm(), ""
            except Exception as exc:
                return "", str(exc)

        def checked(result):
            message, error = result
            self.set_ai_status(error, message)

        self.run_job(check, checked)

    def set_ai_status(self, error="", message="Local AI is ready."):
        self.ai_error = error
        text = ("Local AI unavailable: " + error + "\nOpen Settings to retry. "
                "Course filename rules still work; other files can be edited manually.") if error else message
        self.ai_notice.setText(text)
        self.model_status.setText(text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        expanded = event.size().width() >= 1160
        if hasattr(self, "sidebar"):
            self.sidebar.setFixedWidth(166 if expanded else 64)
        for table in (getattr(self, "review_table", None), getattr(self, "history_table", None)):
            if table is not None:
                QTimer.singleShot(0, table.resizeRowsToContents)
        for button in getattr(self, "nav_buttons", []):
            button.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonTextBesideIcon
                if expanded
                else Qt.ToolButtonStyle.ToolButtonIconOnly
            )
            button.setFixedWidth(146 if expanded else 40)

    def closeEvent(self, event):
        if self.busy:
            self.cancel_work()
            QMessageBox.information(
                self, "Working", "Wait for the current operation to finish, then close."
            )
            event.ignore()
        else:
            event.accept()


def main(startup_error=None):
    from PySide6.QtGui import QFont, QFontDatabase

    app = QApplication([])
    app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    # I load the Windows font so the interface stays readable.
    font_path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "segoeui.ttf"
    if font_path.exists():
        font_id = QFontDatabase.addApplicationFont(str(font_path))
        families = QFontDatabase.applicationFontFamilies(font_id)
        if families:
            app.setFont(QFont(families[0], 10))
    window = MainWindow()
    window.show()
    if startup_error:
        window.set_ai_status(startup_error)
    QTimer.singleShot(0, window.health)
    app.exec()
