from __future__ import annotations

from pathlib import Path

from tokenscope.models import ScanConfig
from tokenscope.scanner import ProjectScanner


def word_counter(text: str) -> int:
    return len(text.split())


def test_scans_text_files_and_sorts_by_token_count(tmp_path: Path) -> None:
    (tmp_path / "small.py").write_text("one two", encoding="utf-8")
    (tmp_path / "large.md").write_text("one two three four", encoding="utf-8")

    summary = ProjectScanner(word_counter).scan(tmp_path)

    assert summary.file_count == 2
    assert summary.total_tokens == 6
    assert summary.files[0].path == "large.md"
    assert summary.files[0].token_count == 4


def test_ignores_generated_and_sensitive_files(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "history.txt").write_text("ignored", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "package.js").write_text("ignored", encoding="utf-8")
    (tmp_path / ".env").write_text("API_KEY=secret", encoding="utf-8")
    (tmp_path / "credentials.json").write_text("{}", encoding="utf-8")
    (tmp_path / "app.py").write_text("hello world", encoding="utf-8")

    summary = ProjectScanner(word_counter).scan(tmp_path)

    assert [item.path for item in summary.files] == ["app.py"]
    assert summary.total_tokens == 2


def test_skips_binary_files(tmp_path: Path) -> None:
    (tmp_path / "image.unknown").write_bytes(b"\x00\x01\x02\x03")
    (tmp_path / "notes.txt").write_text("plain text", encoding="utf-8")

    summary = ProjectScanner(word_counter).scan(tmp_path)

    assert summary.file_count == 1
    assert summary.skipped_files == 1
    assert summary.files[0].path == "notes.txt"


def test_skips_files_over_size_limit(tmp_path: Path) -> None:
    (tmp_path / "large.txt").write_text("x" * 100, encoding="utf-8")
    scanner = ProjectScanner(
        word_counter,
        config=ScanConfig(max_file_size_bytes=10),
    )

    summary = scanner.scan(tmp_path)

    assert summary.file_count == 0
    assert summary.skipped_files == 1


def test_rejects_non_directory(tmp_path: Path) -> None:
    file_path = tmp_path / "file.txt"
    file_path.write_text("hello", encoding="utf-8")

    try:
        ProjectScanner(word_counter).scan(file_path)
    except ValueError as exc:
        assert "not a directory" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Expected ValueError")
