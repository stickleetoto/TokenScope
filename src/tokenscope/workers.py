"""Qt worker thread for keeping scans off the UI thread."""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from .models import ScanSummary
from .scanner import ProjectScanner
from .tokenizers import TokenCounter


class ScanWorker(QThread):
    progress = Signal(int, str)
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, root: str, token_counter: TokenCounter) -> None:
        super().__init__()
        self.root = root
        self.token_counter = token_counter

    def run(self) -> None:
        try:
            scanner = ProjectScanner(self.token_counter)
            summary: ScanSummary = scanner.scan(
                self.root,
                progress=lambda count, path: self.progress.emit(count, path),
            )
            self.completed.emit(summary)
        except Exception as exc:  # surface worker failures in the main window
            self.failed.emit(str(exc))
