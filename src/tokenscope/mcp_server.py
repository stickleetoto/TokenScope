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

    def check_before_read(
        self,
        paths: list[str],
        encoding: str | None = None,
        budget: int | None = None,
    ) -> dict[str, Any]:
        """Count a selected set of files before an agent reads them.

        This is an advisory estimate only. It never returns file contents and
        never blocks or intercepts the agent's subsequent read operation.
        """
        if not isinstance(paths, list) or not 1 <= len(paths) <= 100:
            raise ValueError("Provide between 1 and 100 file paths")
        if budget is not None and (
            isinstance(budget, bool) or not isinstance(budget, int) or budget <= 0
        ):
            raise ValueError("Budget must be a positive integer")
        selected = encoding or self.default_encoding
        counter = self._counter(selected)
        files: list[dict[str, Any]] = []
        seen: set[Path] = set()
        total_tokens = 0
        counted = 0
        skipped = 0

        for raw_path in paths:
            try:
                target, root = self._resolve(raw_path)
                if not target.is_file():
                    raise ValueError("check_before_read accepts files only")
                if target in seen:
                    files.append({
                        "path": self._display_path(target, root),
                        "status": "duplicate",
                        "counted": False,
                        "reason": "Duplicate path; already included in the total",
                    })
                    continue
                seen.add(target)
                summary = ProjectScanner(
                    counter, use_cache=self.use_cache
                ).scan_file(target)
                if not summary.files:
                    reason = (
                        summary.warnings[0]
                        if summary.warnings else "File skipped by default scan policy"
                    )
                    raise ValueError(reason)
                item = summary.files[0]
                total_tokens += item.token_count
                counted += 1
                files.append({
                    "path": self._display_path(target, root),
                    "status": "counted",
                    "counted": True,
                    "tokens": item.token_count,
                    "characters": item.character_count,
                    "bytes": item.size_bytes,
                    "cache_hit": summary.cache_hits > 0,
                })
            except (OSError, ValueError, RuntimeError) as exc:
                skipped += 1
                files.append({
                    "path": str(raw_path),
                    "status": "skipped",
                    "counted": False,
                    "reason": str(exc),
                })

        budget_result = None
        decision = "estimated"
        if budget is not None:
            remaining = budget - total_tokens
            decision = "within_budget" if remaining >= 0 else "over_budget"
            budget_result = {
                "limit": budget,
                "remaining": max(0, remaining),
                "excess": max(0, -remaining),
                "usage_percent": total_tokens / budget * 100,
            }

        return {
            "ok": True,
            "complete": skipped == 0,
            "decision": decision,
            "tokenizer": selected,
            "requested_files": len(paths),
            "counted_files": counted,
            "skipped_files": skipped,
            "total_tokens": total_tokens,
            "budget": budget_result,
            "files": files,
            "scope_note": SCOPE_NOTE,
            "read_policy": (
                "Estimate only. This tool does not return file contents, block reads, "
                "or intercept the agent's file-reading tools."
            ),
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
            "TokenScope is a pre-read token estimator. Before reading one or more "
            "files, call check_before_read with the intended file paths and optional "
            "context budget. Use the returned token estimates to decide what to read. "
            "This is advisory only: it does not intercept or block file reads. "
            "The server returns metadata only and is restricted to explicitly "
            "configured allowed roots."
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
    def check_before_read(
        paths: list[str],
        encoding: str | None = None,
        budget: int | None = None,
    ) -> dict[str, Any]:
        """Estimate token counts for selected files before reading them. Returns no file contents."""
        return service.check_before_read(paths, encoding, budget)

    @server.tool()
    def compare_tokenizers(
        path: str, encodings: list[str] | None = None, top_files: int = 25
    ) -> dict[str, Any]:
        """Compare two or three supported encodings over an allowed file or folder."""
        return service.compare_tokenizers(path, encodings, top_files)

    return server
