"""MCP tools for safe, read-only TokenScope inspection."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from . import __version__
from .compare import Profile, compare_path
from .scanner import ProjectScanner
from .tokenizers import OPENAI_ENCODINGS, TokenCounter, create_tiktoken_counter

DEFAULT_ENCODINGS = tuple(OPENAI_ENCODINGS.values())
SCOPE_NOTE = (
    "Counts cover eligible file text only. Prompt wrappers, system messages, "
    "tool calls and provider-specific request formatting are excluded. "
    "No file contents are returned."
)


class TokenScopeMCPService:
    """Read-only inspection service constrained to explicitly allowed roots."""

    def __init__(
        self,
        roots: list[str | Path],
        *,
        default_encoding: str = "o200k_base",
        use_cache: bool = True,
        counter_factory: Callable[[str], TokenCounter] | None = None,
    ) -> None:
        if not roots:
            raise ValueError("At least one allowed root is required")
        if default_encoding not in DEFAULT_ENCODINGS:
            raise ValueError(f"Unsupported encoding: {default_encoding}")
        resolved: list[Path] = []
        for value in roots:
            root = Path(value).expanduser().resolve(strict=True)
            if not root.is_dir():
                raise ValueError(f"Allowed root is not a directory: {root}")
            if root not in resolved:
                resolved.append(root)
        self.roots = tuple(resolved)
        self.default_encoding = default_encoding
        self.use_cache = use_cache
        self.counter_factory = counter_factory or create_tiktoken_counter

    def list_allowed_roots(self) -> dict[str, Any]:
        """Return the directories this server is permitted to inspect."""
        return {
            "ok": True,
            "roots": [{"id": index, "path": str(root)} for index, root in enumerate(self.roots)],
            "relative_paths_allowed": len(self.roots) == 1,
            "note": "Only paths inside these directories can be inspected.",
        }

    def _resolve(self, raw_path: str) -> tuple[Path, Path]:
        if not raw_path or not raw_path.strip():
            raise ValueError("A non-empty path is required")
        candidate = Path(raw_path).expanduser()
        if candidate.is_absolute():
            requested = candidate
        elif len(self.roots) == 1:
            requested = self.roots[0] / candidate
        else:
            raise ValueError("Use an absolute path when multiple roots are configured")
        if requested.is_symlink():
            raise ValueError("Symbolic-link paths are not allowed")
        try:
            resolved = requested.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise ValueError(f"Path does not exist or cannot be resolved: {raw_path}") from exc
        for root in self.roots:
            try:
                resolved.relative_to(root)
            except ValueError:
                continue
            if resolved.is_file() or resolved.is_dir():
                return resolved, root
            break
        raise ValueError("Path is outside the allowed roots or is not a regular file/folder")

    @staticmethod
    def _display_path(path: Path, root: Path) -> str:
        relative = path.relative_to(root).as_posix()
        return relative or "."

    def _counter(self, encoding: str) -> TokenCounter:
        if encoding not in DEFAULT_ENCODINGS:
            raise ValueError(f"Unsupported encoding: {encoding}")
        return self.counter_factory(encoding)

    def estimate_file_tokens(
        self, path: str, encoding: str | None = None
    ) -> dict[str, Any]:
        """Estimate tokens for one allowed text file without returning its contents."""
        target, root = self._resolve(path)
        if not target.is_file():
            raise ValueError("estimate_file_tokens requires a file path")
        selected = encoding or self.default_encoding
        summary = ProjectScanner(
            self._counter(selected), use_cache=self.use_cache
        ).scan_file(target)
        if not summary.files:
            reason = summary.warnings[0] if summary.warnings else "File was skipped by scan policy"
            raise ValueError(reason)
        item = summary.files[0]
        return {
            "ok": True,
            "path": self._display_path(target, root),
            "tokenizer": selected,
            "tokens": item.token_count,
            "characters": item.character_count,
            "bytes": item.size_bytes,
            "cache_hit": summary.cache_hits > 0,
            "cache_enabled": summary.cache_enabled,
            "cache_error": summary.cache_error,
            "scope_note": SCOPE_NOTE,
        }

    def estimate_project_tokens(
        self, path: str = ".", encoding: str | None = None, top_files: int = 25
    ) -> dict[str, Any]:
        """Estimate project totals and return the largest files, not their contents."""
        if not 1 <= top_files <= 100:
            raise ValueError("top_files must be between 1 and 100")
        target, root = self._resolve(path)
        if not target.is_dir():
            raise ValueError("estimate_project_tokens requires a folder path")
        selected = encoding or self.default_encoding
        summary = ProjectScanner(
            self._counter(selected), use_cache=self.use_cache
        ).scan(target)
        return {
            "ok": True,
            "path": self._display_path(target, root),
            "tokenizer": selected,
            "total_tokens": summary.total_tokens,
            "file_count": summary.file_count,
            "skipped_files": summary.skipped_files,
            "cache": {
                "enabled": summary.cache_enabled,
                "hits": summary.cache_hits,
                "computed": summary.file_count - summary.cache_hits,
                "error": summary.cache_error,
            },
            "top_files": [
                {
                    "path": item.path,
                    "tokens": item.token_count,
                    "characters": item.character_count,
                    "bytes": item.size_bytes,
                }
                for item in summary.files[:top_files]
            ],
            "warnings": list(summary.warnings),
            "scope_note": SCOPE_NOTE,
        }

    def compare_tokenizers(
        self, path: str, encodings: list[str] | None = None, top_files: int = 25
    ) -> dict[str, Any]:
        """Compare two or three supported OpenAI encodings on the same allowed path."""
        if not 1 <= top_files <= 100:
            raise ValueError("top_files must be between 1 and 100")
        target, root = self._resolve(path)
        selected = list(DEFAULT_ENCODINGS) if encodings is None else encodings
        if not 2 <= len(selected) <= 3:
            raise ValueError("Choose between two and three encodings")
        if len(set(selected)) != len(selected):
            raise ValueError("Encoding names must be unique")
        profiles = tuple(Profile(name, self._counter(name)) for name in selected)
        result = compare_path(target, profiles, use_cache=self.use_cache)
        result["path"] = self._display_path(target, root)
        result.pop("root", None)
        result["returned_files"] = min(len(result["files"]), top_files)
        result["truncated"] = len(result["files"]) > top_files
        result["files"] = sorted(
            result["files"],
            key=lambda item: (-max(item["tokens"].values()), item["path"].casefold()),
        )[:top_files]
        result["scope_note"] = SCOPE_NOTE
        return result


def create_mcp_server(
    roots: list[str | Path],
    *,
    default_encoding: str = "o200k_base",
    use_cache: bool = True,
    counter_factory: Callable[[str], TokenCounter] | None = None,
):
    """Build the official MCP Python SDK v2 server."""
    try:
        from mcp.server import MCPServer
    except ImportError as exc:
        raise ImportError(
            "MCP support is optional. Install with: pip install 'tokenscope[mcp]'"
        ) from exc

    service = TokenScopeMCPService(
        roots,
        default_encoding=default_encoding,
        use_cache=use_cache,
        counter_factory=counter_factory,
    )
    server = MCPServer(
        "TokenScope",
        instructions=(
            "TokenScope estimates token counts for files and folders. "
            "Call estimate_file_tokens before reading a file and "
            "estimate_project_tokens before selecting project context. "
            "The server is read-only, returns metadata only, and is restricted "
            "to the explicitly configured allowed roots."
        ),
        version=__version__,
    )

    @server.tool()
    def list_allowed_roots() -> dict[str, Any]:
        """List the filesystem roots that TokenScope is allowed to inspect."""
        return service.list_allowed_roots()

    @server.tool()
    def estimate_file_tokens(path: str, encoding: str | None = None) -> dict[str, Any]:
        """Count tokens in one allowed text file. Returns counts and metadata, never file contents."""
        return service.estimate_file_tokens(path, encoding)

    @server.tool()
    def estimate_project_tokens(
        path: str = ".", encoding: str | None = None, top_files: int = 25
    ) -> dict[str, Any]:
        """Count tokens across an allowed folder and list its largest files."""
        return service.estimate_project_tokens(path, encoding, top_files)

    @server.tool()
    def compare_tokenizers(
        path: str, encodings: list[str] | None = None, top_files: int = 25
    ) -> dict[str, Any]:
        """Compare two or three supported encodings over an allowed file or folder."""
        return service.compare_tokenizers(path, encodings, top_files)

    return server
