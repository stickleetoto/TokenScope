"""Safe, local project-file scanning and token counting."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable, Iterator
from pathlib import Path

from .cache import TokenCache, default_cache_path
from .models import FileResult, ScanConfig, ScanSummary
from .tokenizers import TokenCounter

ProgressCallback = Callable[[int, str], None]


class ProjectScanner:
    """Walk a project, skip common generated/sensitive files, and count tokens."""

    def __init__(
        self,
        token_counter: TokenCounter,
        config: ScanConfig | None = None,
        *,
        use_cache: bool = True,
        cache_path: Path | None = None,
    ) -> None:
        self.token_counter = token_counter
        self.config = config or ScanConfig()
        self.cache_key = getattr(token_counter, "cache_key", None) if use_cache else None
        self.cache_path = (cache_path or default_cache_path()) if self.cache_key else None

    def scan(
        self,
        root: str | Path,
        progress: ProgressCallback | None = None,
    ) -> ScanSummary:
        root_path = Path(root).expanduser().resolve()
        if not root_path.exists():
            raise ValueError(f"Project folder does not exist: {root_path}")
        if not root_path.is_dir():
            raise ValueError(f"Project path is not a directory: {root_path}")

        return self._scan_paths(root_path, self._iter_files(root_path), progress)

    def scan_file(self, filename: str | Path) -> ScanSummary:
        """Inspect one regular file, retaining the normal file exclusions."""
        candidate = Path(filename).expanduser()
        if candidate.is_symlink() or not candidate.is_file():
            raise ValueError(f"Not a regular, non-symlink file: {candidate}")
        path = candidate.resolve()
        if self._is_ignored(path):
            return ScanSummary(
                root=str(path.parent), files=(), skipped_files=1,
                warnings=(f"{path.name}: excluded by default scan policy",),
            )
        return self._scan_paths(path.parent, iter((path,)), None)

    def read_text_file(self, filename: str | Path) -> str:
        """Read one eligible text file using the scanner's normal safety policy."""
        candidate = Path(filename).expanduser()
        if candidate.is_symlink() or not candidate.is_file():
            raise ValueError(f"Not a regular, non-symlink file: {candidate}")
        path = candidate.resolve()
        if self._is_ignored(path):
            raise ValueError(f"File is excluded by default scan policy: {path.name}")
        raw = self._read_candidate(path)
        if raw is None:
            raise ValueError(
                f"File is binary or exceeds the {self.config.max_file_size_bytes}-byte limit"
            )
        return self._decode_text(raw)

    def _scan_paths(
        self, root_path: Path, paths: Iterator[Path], progress: ProgressCallback | None
    ) -> ScanSummary:
        with TokenCache(self.cache_path, self.cache_key) as cache:
            summary = self._inspect_paths(root_path, paths, progress, cache)
        return ScanSummary(
            root=summary.root, files=summary.files, skipped_files=summary.skipped_files,
            warnings=summary.warnings, cache_hits=cache.hits, cache_error=cache.error,
            cache_enabled=bool(self.cache_path and self.cache_key and not cache.error),
        )

    def _inspect_paths(
        self, root_path: Path, paths: Iterator[Path], progress: ProgressCallback | None,
        cache: TokenCache,
    ) -> ScanSummary:
        results: list[FileResult] = []
        warnings: list[str] = []
        skipped = 0
        visited = 0

        for path in paths:
            visited += 1
            try:
                raw = self._read_candidate(path)
                if raw is None:
                    skipped += 1
                    continue
                text = self._decode_text(raw)
                digest = hashlib.sha256(raw).hexdigest() if cache.enabled else ""
                token_count = cache.get(digest)
                if token_count is None:
                    token_count = max(0, int(self.token_counter(text)))
                    cache.put(digest, token_count)
                relative_path = path.relative_to(root_path).as_posix()
                results.append(
                    FileResult(
                        path=relative_path,
                        token_count=max(0, int(token_count)),
                        character_count=len(text),
                        size_bytes=len(raw),
                    )
                )
            except (OSError, UnicodeError, ValueError) as exc:
                skipped += 1
                warnings.append(f"{path.relative_to(root_path).as_posix()}: {exc}")
            finally:
                if progress is not None:
                    progress(visited, path.relative_to(root_path).as_posix())

        results.sort(key=lambda item: (-item.token_count, item.path.casefold()))
        return ScanSummary(
            root=str(root_path),
            files=tuple(results),
            skipped_files=skipped,
            warnings=tuple(warnings),
        )

    def _read_candidate(self, path: Path) -> bytes | None:
        """Read at most the configured limit plus one byte; reject non-text files."""
        if path.is_symlink() or not path.is_file():
            return None
        if path.stat().st_size > self.config.max_file_size_bytes:
            return None
        with path.open("rb") as stream:
            raw = stream.read(self.config.max_file_size_bytes + 1)
        if len(raw) > self.config.max_file_size_bytes or not self._looks_like_text(path, raw):
            return None
        return raw

    def _iter_files(self, root: Path) -> Iterator[Path]:
        for current, directories, filenames in os.walk(root, followlinks=False):
            current_path = Path(current)
            directories[:] = [
                name
                for name in directories
                if name not in self.config.ignored_directories
                and not (current_path / name).is_symlink()
            ]

            for filename in filenames:
                path = current_path / filename
                if path.is_symlink() or self._is_ignored(path):
                    continue
                yield path

    def _is_ignored(self, path: Path) -> bool:
        name = path.name
        lowered = name.casefold()
        if self.cache_path is not None and path.parent == self.cache_path.parent and (
            name == self.cache_path.name or name in {
                self.cache_path.name + suffix for suffix in ("-journal", "-wal", "-shm")
            }
        ):
            return True
        if name in self.config.ignored_names:
            return True
        if path.suffix.casefold() in self.config.ignored_suffixes:
            return True
        # Do not inspect dotenv files; they commonly contain credentials.
        if lowered == ".env" or lowered.startswith(".env.") or lowered.startswith(".env-"):
            return True
        return False

    def _looks_like_text(self, path: Path, raw: bytes) -> bool:
        if b"\x00" in raw[:8192]:
            return False
        if path.name in self.config.known_text_names:
            return True
        if not raw:
            return True

        # Known source/config/document suffixes are treated as text even if a
        # small section contains unusual bytes; decoding replaces invalid bytes.
        text_suffixes = {
            ".py", ".pyi", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx",
            ".html", ".htm", ".css", ".scss", ".sass", ".less", ".json",
            ".jsonc", ".json5", ".yaml", ".yml", ".toml", ".ini", ".cfg",
            ".conf", ".md", ".mdx", ".txt", ".rst", ".xml", ".csv", ".tsv",
            ".sql", ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd", ".c",
            ".h", ".cc", ".cpp", ".hpp", ".cs", ".java", ".kt", ".kts",
            ".go", ".rs", ".php", ".rb", ".swift", ".dart", ".vue", ".svelte",
            ".ipynb", ".graphql", ".gql", ".proto", ".tf", ".hcl", ".gradle",
            ".properties", ".lock", ".rst", ".tex", ".log", ".diff", ".patch",
        }
        if path.suffix.casefold() in text_suffixes:
            return True

        sample = raw[:8192]
        try:
            sample.decode("utf-8-sig")
            return True
        except UnicodeDecodeError:
            return False

    @staticmethod
    def _decode_text(raw: bytes) -> str:
        return raw.decode("utf-8-sig", errors="replace")
