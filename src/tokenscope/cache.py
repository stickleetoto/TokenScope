"""Bounded, local content-addressed token count cache."""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

MAX_ENTRIES = 100_000


def default_cache_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "TokenScope" / "counts-v1.sqlite3"


class TokenCache:
    """One scan's connection. Cache failures never prevent token counting."""

    def __init__(self, path: Path | None, tokenizer_key: str | None) -> None:
        self.path = path
        self.key = tokenizer_key
        self.connection: sqlite3.Connection | None = None
        self.pending: dict[str, int] = {}
        self.hits = 0
        self.error: str | None = None

    @property
    def enabled(self) -> bool:
        return self.connection is not None and self.error is None

    def __enter__(self) -> TokenCache:
        if self.path is None or not self.key:
            return self
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.connection = sqlite3.connect(self.path, timeout=0.25)
            self.connection.execute(
                "CREATE TABLE IF NOT EXISTS counts ("
                "id INTEGER PRIMARY KEY, tokenizer TEXT NOT NULL, digest TEXT NOT NULL, "
                "tokens INTEGER NOT NULL CHECK(tokens >= 0), UNIQUE(tokenizer, digest))"
            )
        except (OSError, sqlite3.Error) as exc:
            self.error = f"Cache unavailable: {exc}"
        return self

    def get(self, digest: str) -> int | None:
        if not self.enabled:
            return None
        if digest in self.pending:
            self.hits += 1
            return self.pending[digest]
        try:
            row = self.connection.execute(
                "SELECT tokens FROM counts WHERE tokenizer = ? AND digest = ?",
                (self.key, digest),
            ).fetchone()
        except sqlite3.Error as exc:
            self.error = f"Cache read failed: {exc}"
            return None
        if row is not None and isinstance(row[0], int) and row[0] >= 0:
            self.hits += 1
            return row[0]
        return None

    def put(self, digest: str, tokens: int) -> None:
        if self.enabled:
            self.pending[digest] = tokens
            if len(self.pending) >= 1000:
                self.flush()

    def flush(self) -> None:
        if not self.enabled or not self.pending:
            return
        try:
            with self.connection:
                self.connection.executemany(
                    "INSERT OR REPLACE INTO counts(tokenizer, digest, tokens) VALUES (?, ?, ?)",
                    ((self.key, digest, count) for digest, count in self.pending.items()),
                )
                self.connection.execute(
                    "DELETE FROM counts WHERE id <= (SELECT id FROM counts "
                    "ORDER BY id DESC LIMIT 1 OFFSET ?)", (MAX_ENTRIES,),
                )
        except (sqlite3.Error, OverflowError) as exc:
            self.error = f"Cache write failed: {exc}"
        finally:
            self.pending.clear()

    def __exit__(self, exc_type, exc, traceback) -> None:
        try:
            if exc_type is None:
                self.flush()
        finally:
            if self.connection is not None:
                self.connection.close()
