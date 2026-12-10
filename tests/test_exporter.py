from __future__ import annotations

import json
from pathlib import Path

from tokenscope.exporter import export_summary
from tokenscope.scanner import ProjectScanner


def test_exports_json_report(tmp_path: Path) -> None:
    (tmp_path / "hello.txt").write_text("hello world", encoding="utf-8")
    summary = ProjectScanner(lambda text: len(text.split())).scan(tmp_path)
    destination = tmp_path / "report.json"

    written = export_summary(summary, destination, "test tokenizer")
    payload = json.loads(written.read_text(encoding="utf-8"))

    assert payload["tool"] == "TokenScope"
    assert payload["totals"]["tokens"] == 2
    assert payload["files"][0]["path"] == "hello.txt"
    assert "Prompt wrappers" in payload["scope_note"]
