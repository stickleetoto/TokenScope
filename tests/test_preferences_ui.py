import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from tokenscope.models import ScanSummary
from tokenscope.ui import MainWindow


def test_preferences_roundtrip(tmp_path):
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / 'settings.ini'), QSettings.Format.IniFormat)
    first = MainWindow(settings)
    first.budget_spin.setValue(32000)
    first.tokenizer_combo.setCurrentIndex(first.tokenizer_combo.findData('cl100k_base'))
    first._on_scan_completed(ScanSummary(str(tmp_path), ()))
    first.close()
    second = MainWindow(settings)
    try:
        assert second.budget_spin.value() == 32000
        assert second.tokenizer_combo.currentData() == 'cl100k_base'
        assert second.folder_edit.text() == str(tmp_path)
        assert second.recent_combo.count() == 2
        assert second._summary is None
    finally:
        second.close()
        app.processEvents()
