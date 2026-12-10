"""PySide6 desktop interface for TokenScope v0.2.0."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QProgressBar,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .budget import budget_usage
from .exporter import export_csv, export_summary
from .filtering import available_extensions, filter_files
from .models import ScanSummary
from .preferences import dropped_folder, recent_folders
from .tokenizers import (
    OPENAI_ENCODINGS,
    TokenizerUnavailable,
    create_huggingface_counter,
    create_tiktoken_counter,
)
from .workers import ScanWorker


class SortableTableWidgetItem(QTableWidgetItem):
    """Table cell that sorts by an attached numeric value when available."""

    def __lt__(self, other: QTableWidgetItem) -> bool:
        left = self.data(Qt.ItemDataRole.UserRole)
        right = other.data(Qt.ItemDataRole.UserRole)
        if left is not None and right is not None:
            return left < right
        return super().__lt__(other)


class MetricCard(QFrame):
    def __init__(self, label: str, value: str = "—") -> None:
        super().__init__()
        self.setObjectName("MetricCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        self.label = QLabel(label)
        self.label.setObjectName("MetricLabel")
        self.value = QLabel(value)
        self.value.setObjectName("MetricValue")
        layout.addWidget(self.label)
        layout.addWidget(self.value)

    def set_value(self, value: str) -> None:
        self.value.setText(value)


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings | None = None) -> None:
        super().__init__()
        self._settings = settings if settings is not None else QSettings("TokenScope", "TokenScope")
        self._recent_folders: list[str] = []
        self.setAcceptDrops(True)
        self.setWindowTitle("TokenScope")
        self.resize(1120, 760)
        self._worker: ScanWorker | None = None
        self._summary: ScanSummary | None = None
        self._tokenizer_label = ""
        self._local_tokenizer_path = ""
        self._build_ui()
        self._apply_style()
        self._load_preferences()

    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(28, 24, 28, 22)
        root.setSpacing(16)

        header = QHBoxLayout()
        title_group = QVBoxLayout()
        title = QLabel("TokenScope")
        title.setObjectName("AppTitle")
        subtitle = QLabel("Know your tokens. Inspect project context before you send it.")
        subtitle.setObjectName("Subtitle")
        title_group.addWidget(title)
        title_group.addWidget(subtitle)
        header.addLayout(title_group)
        header.addStretch(1)
        self.export_button = QPushButton("Export JSON")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self._export_json)
        header.addWidget(self.export_button)
        self.csv_button = QPushButton("Export CSV")
        self.csv_button.setEnabled(False)
        self.csv_button.clicked.connect(self._export_csv)
        header.addWidget(self.csv_button)
        root.addLayout(header)

        controls = QFrame()
        controls.setObjectName("ControlPanel")
        controls_layout = QVBoxLayout(controls)
        controls_layout.setContentsMargins(16, 14, 16, 14)
        controls_layout.setSpacing(10)

        folder_row = QHBoxLayout()
        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText("Choose or drop a project folder…")
        self.folder_edit.setAcceptDrops(False)
        browse_button = QPushButton("Browse")
        browse_button.clicked.connect(self._browse_folder)
        folder_row.addWidget(self.folder_edit, 1)
        folder_row.addWidget(browse_button)
        self.recent_combo = QComboBox()
        self.recent_combo.setMaximumWidth(280)
        self.recent_combo.activated.connect(self._choose_recent_folder)
        folder_row.addWidget(self.recent_combo)
        controls_layout.addLayout(folder_row)

        options_row = QHBoxLayout()
        self.tokenizer_combo = QComboBox()
        for label, encoding in OPENAI_ENCODINGS.items():
            self.tokenizer_combo.addItem(label, encoding)
        self.tokenizer_combo.addItem("Local Hugging Face tokenizer.json", "local_hf")
        self.tokenizer_combo.currentIndexChanged.connect(self._on_tokenizer_changed)

        self.local_tokenizer_button = QPushButton("Choose tokenizer.json")
        self.local_tokenizer_button.setEnabled(False)
        self.local_tokenizer_button.clicked.connect(self._browse_tokenizer)

        budget_label = QLabel("Context budget")
        self.budget_spin = QSpinBox()
        self.budget_spin.setRange(1_000, 2_000_000)
        self.budget_spin.setSingleStep(8_000)
        self.budget_spin.setValue(128_000)
        self.budget_spin.setSuffix(" tokens")

        self.scan_button = QPushButton("Analyze project")
        self.scan_button.setObjectName("PrimaryButton")
        self.scan_button.clicked.connect(self._start_scan)

        options_row.addWidget(self.tokenizer_combo, 1)
        options_row.addWidget(self.local_tokenizer_button)
        options_row.addSpacing(8)
        options_row.addWidget(budget_label)
        options_row.addWidget(self.budget_spin)
        options_row.addWidget(self.scan_button)
        controls_layout.addLayout(options_row)
        root.addWidget(controls)

        metrics = QHBoxLayout()
        self.tokens_card = MetricCard("TOTAL TOKENS")
        self.files_card = MetricCard("TEXT FILES")
        self.chars_card = MetricCard("CHARACTERS")
        self.budget_card = MetricCard("CONTEXT BUDGET")
        for card in (self.tokens_card, self.files_card, self.chars_card, self.budget_card):
            metrics.addWidget(card, 1)
        root.addLayout(metrics)

        budget_row = QHBoxLayout()
        self.budget_label = QLabel("Context budget usage")
        self.budget_label.setObjectName("SectionLabel")
        self.budget_bar = QProgressBar()
        self.budget_bar.setRange(0, 100)
        self.budget_bar.setValue(0)
        self.budget_bar.setFormat("%p%")
        budget_row.addWidget(self.budget_label)
        budget_row.addWidget(self.budget_bar, 1)
        root.addLayout(budget_row)

        table_heading = QHBoxLayout()
        table_title = QLabel("File breakdown")
        table_title.setObjectName("SectionTitle")
        self.result_label = QLabel("No scan yet")
        self.result_label.setObjectName("MutedLabel")
        table_heading.addWidget(table_title)
        table_heading.addStretch(1)
        table_heading.addWidget(self.result_label)
        root.addLayout(table_heading)

        filter_row = QHBoxLayout()
        self.file_filter = QLineEdit()
        self.file_filter.setPlaceholderText("Filter by file name or path…")
        self.file_filter.setClearButtonEnabled(True)
        self.file_filter.textChanged.connect(self._filter_table)
        self.extension_filter = QComboBox()
        self.extension_filter.addItem("All extensions", None)
        self.extension_filter.currentIndexChanged.connect(self._filter_table)
        self.filter_count_label = QLabel("0 files")
        self.filter_count_label.setObjectName("MutedLabel")
        filter_row.addWidget(self.file_filter, 1)
        filter_row.addWidget(self.extension_filter)
        filter_row.addWidget(self.filter_count_label)
        root.addLayout(filter_row)

        self.table = QTableWidget(0, 4)
        self.table.setAcceptDrops(False)
        self.table.setHorizontalHeaderLabels(["File", "Tokens", "Characters", "Size"])
        self.table.setSortingEnabled(True)
        self.table.sortItems(1, Qt.SortOrder.DescendingOrder)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        root.addWidget(self.table, 1)

        selection_row = QHBoxLayout()
        self.selection_label = QLabel("0 selected · 0 tokens")
        self.selection_label.setObjectName("SectionLabel")
        selection_row.addWidget(self.selection_label, 1)
        self.select_visible_button = QPushButton("Select visible files")
        self.select_visible_button.clicked.connect(self.table.selectAll)
        self.select_visible_button.setEnabled(False)
        selection_row.addWidget(self.select_visible_button)
        clear_selection_button = QPushButton("Clear selection")
        clear_selection_button.clicked.connect(self.table.clearSelection)
        selection_row.addWidget(clear_selection_button)
        root.addLayout(selection_row)
        self.table.itemSelectionChanged.connect(self._refresh_selection)

        footer = QHBoxLayout()
        self.status_label = QLabel("Ready · Files are analyzed locally on this device.")
        self.status_label.setObjectName("MutedLabel")
        footer.addWidget(self.status_label, 1)
        self.scope_note = QLabel("File text only · No prompt wrappers or tool overhead")
        self.scope_note.setObjectName("MutedLabel")
        footer.addWidget(self.scope_note)
        root.addLayout(footer)

        self.setCentralWidget(central)
        self.budget_spin.valueChanged.connect(self._refresh_budget)
        self.budget_spin.valueChanged.connect(self._refresh_selection)

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow, QWidget { background: #11151d; color: #e8edf5; font-size: 13px; }
            QLineEdit, QComboBox, QSpinBox {
                background: #1a2230; border: 1px solid #303c4e; border-radius: 7px;
                padding: 9px 10px; color: #e8edf5; min-height: 20px;
            }
            QPushButton {
                background: #263246; border: 1px solid #3b4b62; border-radius: 7px;
                padding: 9px 14px; color: #edf3fb; font-weight: 600;
            }
            QPushButton:hover { background: #34445c; }
            QPushButton:disabled { color: #778397; background: #1a2230; }
            QPushButton#PrimaryButton { background: #3977d5; border-color: #3977d5; }
            QPushButton#PrimaryButton:hover { background: #4b89e8; }
            QFrame#ControlPanel, QFrame#MetricCard {
                background: #171e29; border: 1px solid #2a3546; border-radius: 10px;
            }
            QLabel#AppTitle { font-size: 28px; font-weight: 750; color: #f4f7fb; }
            QLabel#Subtitle, QLabel#MutedLabel, QLabel#MetricLabel { color: #93a0b3; }
            QLabel#MetricValue { font-size: 24px; font-weight: 700; color: #f4f7fb; }
            QLabel#SectionTitle { font-size: 16px; font-weight: 700; }
            QLabel#SectionLabel { color: #b7c3d4; font-weight: 600; }
            QTableWidget {
                background: #151c27; alternate-background-color: #192230;
                border: 1px solid #2a3546; border-radius: 8px; gridline-color: #273244;
                selection-background-color: #294a77; selection-color: #ffffff;
            }
            QHeaderView::section {
                background: #202b3b; color: #aebbd0; border: none;
                border-bottom: 1px solid #344258; padding: 10px; font-weight: 650;
            }
            QProgressBar {
                background: #202a39; border: 1px solid #344258; border-radius: 6px;
                text-align: center; color: #f4f7fb; min-height: 16px;
            }
            QProgressBar::chunk { background: #3977d5; border-radius: 5px; }
            """
        )

    def _load_preferences(self) -> None:
        stored = self._settings.value("recent_folders", [], type=list)
        self._recent_folders = recent_folders([item for item in stored if isinstance(item, str)])
        self._refresh_recent_folders()
        if self._recent_folders:
            self.folder_edit.setText(self._recent_folders[0])
        profile = self._settings.value("tokenizer", "o200k_base", type=str)
        index = self.tokenizer_combo.findData(profile)
        if index >= 0:
            self.tokenizer_combo.setCurrentIndex(index)
        self._local_tokenizer_path = self._settings.value("local_tokenizer", "", type=str)
        if self._local_tokenizer_path and Path(self._local_tokenizer_path).is_file():
            self.local_tokenizer_button.setText(Path(self._local_tokenizer_path).name)
        else:
            self._local_tokenizer_path = ""
        try:
            budget = int(self._settings.value("budget", 128_000))
        except (TypeError, ValueError):
            budget = 128_000
        self.budget_spin.setValue(budget)

    def _save_preferences(self) -> None:
        self._settings.setValue("recent_folders", self._recent_folders)
        self._settings.setValue("tokenizer", self.tokenizer_combo.currentData())
        self._settings.setValue("local_tokenizer", self._local_tokenizer_path)
        self._settings.setValue("budget", self.budget_spin.value())
        self._settings.sync()

    def _refresh_recent_folders(self) -> None:
        self.recent_combo.clear()
        self.recent_combo.addItem("Recent folders", None)
        for folder in self._recent_folders:
            self.recent_combo.addItem(folder, folder)
        self.recent_combo.setEnabled(bool(self._recent_folders))

    def _choose_recent_folder(self, index: int) -> None:
        folder = self.recent_combo.itemData(index)
        if folder and Path(folder).is_dir():
            self.folder_edit.setText(folder)
        self.recent_combo.setCurrentIndex(0)

    def _drop_folder(self, event) -> str | None:
        if self._worker is not None or not event.mimeData().hasUrls():
            return None
        urls = event.mimeData().urls()
        if not all(url.isLocalFile() for url in urls):
            return None
        return dropped_folder([url.toLocalFile() for url in urls])

    def dragEnterEvent(self, event) -> None:
        if self._drop_folder(event) is not None:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        folder = self._drop_folder(event)
        if folder is not None:
            self.folder_edit.setText(folder)
            self.status_label.setText("Folder selected. Click Analyze project to scan.")
            event.acceptProposedAction()
        else:
            event.ignore()

    def closeEvent(self, event) -> None:
        if self._worker is not None:
            self.status_label.setText("A scan is running. Close after it finishes.")
            event.ignore()
            return
        self._save_preferences()
        super().closeEvent(event)

    def _browse_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose project folder")
        if folder:
            self.folder_edit.setText(folder)

    def _on_tokenizer_changed(self) -> None:
        is_local = self.tokenizer_combo.currentData() == "local_hf"
        self.local_tokenizer_button.setEnabled(is_local)

    def _browse_tokenizer(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Hugging Face tokenizer.json",
            "",
            "Tokenizer JSON (tokenizer.json);;JSON files (*.json)",
        )
        if filename:
            self._local_tokenizer_path = filename
            self.local_tokenizer_button.setText(Path(filename).name)

    def _start_scan(self) -> None:
        folder = self.folder_edit.text().strip()
        if not folder or not Path(folder).expanduser().is_dir():
            QMessageBox.warning(self, "Choose a folder", "Select an existing project folder first.")
            return

        profile = self.tokenizer_combo.currentData()
        try:
            if profile == "local_hf":
                if not self._local_tokenizer_path:
                    self._browse_tokenizer()
                if not self._local_tokenizer_path:
                    return
                counter = create_huggingface_counter(self._local_tokenizer_path)
                self._tokenizer_label = f"Local tokenizer: {Path(self._local_tokenizer_path).name}"
            else:
                counter = create_tiktoken_counter(str(profile))
                self._tokenizer_label = str(self.tokenizer_combo.currentText())
        except TokenizerUnavailable as exc:
            QMessageBox.critical(self, "Tokenizer unavailable", str(exc))
            return

        self._summary = None
        self.export_button.setEnabled(False)
        self.csv_button.setEnabled(False)
        self.scan_button.setEnabled(False)
        self._filter_table()
        for card in (self.tokens_card, self.files_card, self.chars_card):
            card.set_value("—")
        self._refresh_budget()
        self.result_label.setText("Scanning…")
        self.status_label.setText("Reading local text files and counting tokens…")
        self._worker = ScanWorker(folder, counter)
        self._worker.progress.connect(self._on_progress)
        self._worker.completed.connect(self._on_scan_completed)
        self._worker.failed.connect(self._on_scan_failed)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _reset_extension_filter(self) -> None:
        previous = self.extension_filter.currentData()
        blocked = self.extension_filter.blockSignals(True)
        try:
            self.extension_filter.clear()
            self.extension_filter.addItem("All extensions", None)
            if self._summary is not None:
                for extension in available_extensions(self._summary.files):
                    self.extension_filter.addItem(extension or "No extension", extension)
            for index in range(self.extension_filter.count()):
                if self.extension_filter.itemData(index) == previous:
                    self.extension_filter.setCurrentIndex(index)
                    break
        finally:
            self.extension_filter.blockSignals(blocked)

    def _filter_table(self, _value: str | int | None = None) -> None:
        """Rebuild from the filtered result set, so sorting cannot hide wrong rows."""
        files = self._summary.files if self._summary is not None else ()
        visible = filter_files(files, self.file_filter.text(), self.extension_filter.currentData())
        header = self.table.horizontalHeader()
        sort_column, sort_order = header.sortIndicatorSection(), header.sortIndicatorOrder()
        self.table.setSortingEnabled(False)
        self.table.clearSelection()
        self.table.setRowCount(len(visible))
        for row, item in enumerate(visible):
            values = [
                item.path,
                f"{item.token_count:,}",
                f"{item.character_count:,}",
                self._format_bytes(item.size_bytes),
            ]
            numeric_values = {1: item.token_count, 2: item.character_count, 3: item.size_bytes}
            for column, value in enumerate(values):
                cell = SortableTableWidgetItem(value)
                if column > 0:
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    cell.setData(Qt.ItemDataRole.UserRole, numeric_values[column])
                self.table.setItem(row, column, cell)
        self.table.setSortingEnabled(True)
        if sort_column >= 0:
            self.table.sortItems(sort_column, sort_order)
        visible_tokens = sum(item.token_count for item in visible)
        self.filter_count_label.setText(
            f"{len(visible):,} / {len(files):,} files · {visible_tokens:,} tokens"
        )

        self.select_visible_button.setEnabled(bool(visible))
        self._refresh_selection()

    def _refresh_selection(self, _value: int | None = None) -> None:
        rows = self.table.selectionModel().selectedRows(1)
        total = sum(int(index.data(Qt.ItemDataRole.UserRole) or 0) for index in rows)
        percent = budget_usage(total, self.budget_spin.value())
        self.selection_label.setText(
            f"{len(rows):,} selected · {total:,} tokens · {percent:.1f}% of budget"
        )

    def _refresh_budget(self, _value: int | None = None) -> None:
        if self._summary is None:
            self.budget_card.set_value("—")
            self.budget_bar.setValue(0)
            self.budget_bar.setFormat("No scan yet")
            self.budget_label.setText("Context budget usage")
            return
        budget = self.budget_spin.value()
        total = self._summary.total_tokens
        percent = budget_usage(total, budget)
        self.budget_card.set_value(f"{percent:.1f}%")
        self.budget_bar.setValue(min(100, round(percent)))
        self.budget_bar.setFormat(f"{percent:.1f}% of {budget:,}")
        if total > budget:
            self.budget_label.setText(f"Over budget by {total - budget:,} tokens")
        else:
            self.budget_label.setText(f"{budget - total:,} tokens remaining")

    def _on_progress(self, count: int, relative_path: str) -> None:
        self.status_label.setText(f"Scanning {count:,}: {relative_path}")

    def _on_scan_completed(self, summary: ScanSummary) -> None:
        self._summary = summary
        self._recent_folders = recent_folders(self._recent_folders, summary.root)
        self._refresh_recent_folders()
        self._save_preferences()
        self.tokens_card.set_value(f"{summary.total_tokens:,}")
        self.files_card.set_value(f"{summary.file_count:,}")
        self.chars_card.set_value(f"{summary.total_characters:,}")
        self._refresh_budget()
        self._reset_extension_filter()
        self._filter_table()

        self.result_label.setToolTip(summary.root)
        self.result_label.setText(
            f"{summary.file_count:,} files · {summary.skipped_files:,} skipped · {self._tokenizer_label}"
        )
        warning_text = f" · {len(summary.warnings)} read warnings" if summary.warnings else ""
        self.status_label.setText(
            f"Analysis complete. {summary.total_tokens:,} tokens across {summary.file_count:,} files."
            f" · {summary.cache_hits:,} cached{warning_text}"
            f"{' · Cache unavailable' if summary.cache_error else ''}"
        )
        self.export_button.setEnabled(True)
        self.csv_button.setEnabled(True)

    def _on_scan_failed(self, message: str) -> None:
        self.status_label.setText("Analysis failed.")
        QMessageBox.critical(self, "Analysis failed", message)

    def _on_worker_finished(self) -> None:
        self.scan_button.setEnabled(True)
        self._worker = None

    def _export_json(self) -> None:
        if self._summary is None:
            return
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Export scan report",
            "tokenscope-report.json",
            "JSON files (*.json)",
        )
        if not filename:
            return
        try:
            output = export_summary(self._summary, filename, self._tokenizer_label)
        except OSError as exc:
            QMessageBox.critical(self, "Export failed", str(exc))
            return
        self.status_label.setText(f"Report saved: {output}")

    def _export_csv(self) -> None:
        if self._summary is None:
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export full scan as CSV", "tokenscope-report.csv", "CSV files (*.csv)"
        )
        if not filename:
            return
        try:
            output = export_csv(self._summary, filename, self._tokenizer_label)
        except OSError as exc:
            QMessageBox.critical(self, "Export failed", str(exc))
            return
        self.status_label.setText(f"CSV report saved: {output}")

    @staticmethod
    def _format_bytes(value: int) -> str:
        if value < 1024:
            return f"{value} B"
        if value < 1024 * 1024:
            return f"{value / 1024:.1f} KB"
        return f"{value / (1024 * 1024):.1f} MB"


def run_app() -> int:
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    window.show()
    return app.exec()
