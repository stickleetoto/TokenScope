"""JSON export helpers."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .models import ScanSummary


def export_summary(summary: ScanSummary, destination: str | Path, encoding_label: str) -> Path:
    """Write a scan summary to JSON and return the output path."""

    output_path = Path(destination).expanduser().resolve()
    payload = {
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
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return output_path
