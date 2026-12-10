"""Safe, local project-file scanning and token counting."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path

from .models import FileResult, ScanConfig, ScanSummary
from .tokenizers import TokenCounter

ProgressCallback = Callable[[int, str], None]


class ProjectScanner:
    """Walk a project, skip common generated/sensitive files, and count tokens."""

    def __init__(
        self,
        token_counter: TokenCounter,
        config: ScanConfig | None = None,
    ) -> None:
        self.token_counter = token_counter
        self.config = config or ScanConfig()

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

        results: list[FileResult] = []
        warnings: list[str] = []
        skipped = 0
        visited = 0

        for path in self._iter_files(root_path):
            visited += 1
            try:
                size = path.stat().st_size
                if size > self.config.max_file_size_bytes:
                    skipped += 1
                    continue

                raw = path.read_bytes()
                if not self._looks_like_text(path, raw):
                    skipped += 1
                    continue

                text = self._decode_text(raw)
                token_count = self.token_counter(text)
                relative_path = path.relative_to(root_path).as_posix()
                results.append(
                    FileResult(
                        path=relative_path,
                        token_count=max(0, int(token_count)),
                        character_count=len(text),
                        size_bytes=size,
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
