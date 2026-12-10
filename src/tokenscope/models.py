"""Shared data structures used by the scanner and user interface."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True, slots=True)
class FileResult:
    """Token statistics for one successfully inspected text file."""

    path: str
    token_count: int
    character_count: int
    size_bytes: int


@dataclass(frozen=True, slots=True)
class ScanSummary:
    """Aggregated result for a project scan."""

    root: str
    files: tuple[FileResult, ...]
    skipped_files: int = 0
    warnings: tuple[str, ...] = field(default_factory=tuple)
    cache_hits: int = 0
    cache_error: str | None = None
    cache_enabled: bool = False

    @property
    def total_tokens(self) -> int:
        return sum(item.token_count for item in self.files)

    @property
    def total_characters(self) -> int:
        return sum(item.character_count for item in self.files)

    @property
    def total_bytes(self) -> int:
        return sum(item.size_bytes for item in self.files)

    @property
    def file_count(self) -> int:
        return len(self.files)


@dataclass(frozen=True, slots=True)
class ScanConfig:
    """Default scan limits and exclusions."""

    max_file_size_bytes: int = 2 * 1024 * 1024
    ignored_directories: frozenset[str] = frozenset(
        {
            ".git",
            ".venv",
            "venv",
            "env",
            "node_modules",
            "__pycache__",
            ".pytest_cache",
            ".mypy_cache",
            ".ruff_cache",
            ".tox",
            ".next",
            ".nuxt",
            ".cache",
            ".idea",
            ".gradle",
            "build",
            "dist",
            "target",
            "vendor",
            "coverage",
            "Pods",
        }
    )
    ignored_names: frozenset[str] = frozenset(
        {
            ".npmrc",
            ".pypirc",
            ".netrc",
            "credentials.json",
            "secrets.json",
            "service-account.json",
            "id_rsa",
            "id_ed25519",
            "package-lock.json",
            "pnpm-lock.yaml",
            "yarn.lock",
            "poetry.lock",
            "Pipfile.lock",
        }
    )
    ignored_suffixes: frozenset[str] = frozenset(
        {
            ".pyc",
            ".pyo",
            ".exe",
            ".dll",
            ".so",
            ".dylib",
            ".bin",
            ".dat",
            ".db",
            ".sqlite",
            ".sqlite3",
            ".pem",
            ".key",
            ".p12",
            ".pfx",
            ".jks",
            ".keystore",
            ".png",
            ".jpg",
            ".jpeg",
            ".gif",
            ".webp",
            ".ico",
            ".bmp",
            ".tif",
            ".tiff",
            ".mp3",
            ".wav",
            ".ogg",
            ".mp4",
            ".mov",
            ".avi",
            ".zip",
            ".gz",
            ".7z",
            ".rar",
            ".tar",
            ".pdf",
            ".woff",
            ".woff2",
            ".ttf",
            ".otf",
            ".class",
            ".jar",
            ".wasm",
        }
    )
    known_text_names: frozenset[str] = frozenset(
        {
            "Dockerfile",
            "Containerfile",
            "Makefile",
            "GNUmakefile",
            "Justfile",
            "Procfile",
            "Gemfile",
            "Rakefile",
            "Brewfile",
            "LICENSE",
            "NOTICE",
            ".gitignore",
            ".gitattributes",
            ".editorconfig",
            ".dockerignore",
        }
    )
