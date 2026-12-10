"""JSON and CSV export helpers."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from .models import ScanSummary


def summary_payload(summary: ScanSummary, encoding_label: str) -> dict:
    """Build the shared JSON report for both the GUI and CLI."""
    return {
        "tool": "TokenScope",
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "root": summary.root,
        "tokenizer": encoding_label,
        "scope_note": (
            "Counts cover file text only. Prompt wrappers, system messages, tool calls, "
            "and model-specific chat formatting are not included."
        ),
        "totals": {
            "files": summary.file_count,
            "tokens": summary.total_tokens,
            "characters": summary.total_characters,
            "bytes": summary.total_bytes,
            "skipped_files": summary.skipped_files,
        },
        "cache": {
            "enabled": summary.cache_enabled,
            "hits": summary.cache_hits,
            "computed": summary.file_count - summary.cache_hits,
            "error": summary.cache_error,
        },
        "files": [
            {
                "path": item.path,
                "tokens": item.token_count,
                "characters": item.character_count,
                "bytes": item.size_bytes,
            }
            for item in summary.files
        ],
        "warnings": list(summary.warnings),
    }


def export_summary(summary: ScanSummary, destination: str | Path, encoding_label: str) -> Path:
    """Write a scan summary to JSON and return the output path."""
    output_path = Path(destination).expanduser().resolve()
    output_path.write_text(
        json.dumps(summary_payload(summary, encoding_label), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return output_path


def _spreadsheet_text(value: str) -> str:
    """Neutralize formula-like text when a CSV is opened in a spreadsheet."""
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export_csv(summary: ScanSummary, destination: str | Path, encoding_label: str) -> Path:
    """Export the full scan as an Excel-friendly UTF-8 CSV, without file contents."""
    output_path = Path(destination).expanduser().resolve()
    with output_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["path", "tokens", "characters", "bytes", "tokenizer"])
        for item in summary.files:
            writer.writerow([
                _spreadsheet_text(item.path), item.token_count, item.character_count,
                item.size_bytes, _spreadsheet_text(encoding_label),
            ])
    return output_path
