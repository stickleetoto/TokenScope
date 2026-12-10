import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from tokenscope.models import FileResult, ScanSummary
from tokenscope.ui import MainWindow


def test_selection_updates_after_filter_and_budget_change(tmp_path):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    try:
        window._on_scan_completed(ScanSummary('.', (
            FileResult('a.py', 100, 100, 100), FileResult('b.md', 300, 300, 300),
        )))
        window.budget_spin.setValue(1000)
        window.table.selectAll()
        assert window.selection_label.text() == '2 selected · 400 tokens · 40.0% of budget'
        window.budget_spin.setValue(2000)
        assert window.selection_label.text() == '2 selected · 400 tokens · 20.0% of budget'
        window.file_filter.setText('.py')
        assert window.selection_label.text() == '0 selected · 0 tokens · 0.0% of budget'
        window.select_visible_button.click()
        assert window.selection_label.text() == '1 selected · 100 tokens · 5.0% of budget'
        assert window._summary.total_tokens == 400
    finally:
        window.close()
        app.processEvents()
