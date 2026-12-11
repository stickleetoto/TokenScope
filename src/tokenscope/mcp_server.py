"""Minimal read-only MCP server for pre-read token estimates."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from . import __version__
from .scanner import ProjectScanner
from .tokenizers import OPENAI_ENCODINGS, TokenCounter, create_tiktoken_counter

SUPPORTED_ENCODINGS = tuple(OPENAI_ENCODINGS.values())
SCOPE_NOTE = (
    "Counts cover eligible file text only. They exclude system prompts, conversation "
    "history, tool definitions, message framing, and provider-specific request overhead. "
    "No file contents are returned."
)


class TokenScopeMCPService:
    """Estimate token counts for selected files inside explicitly allowed roots."""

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
        if default_encoding not in SUPPORTED_ENCODINGS:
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
        """List the directories this server may inspect."""
        return {
            "ok": True,
            "roots": [str(root) for root in self.roots],
            "relative_paths_allowed": len(self.roots) == 1,
        }

    def _resolve(self, raw_path: str) -> tuple[Path, Path]:
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValueError("Each path must be a non-empty string")

        candidate = Path(raw_path).expanduser()
        if candidate.is_absolute():
            requested = candidate
        elif len(self.roots) == 1:
            requested = self.roots[0] / candidate
        else:
            raise ValueError("Use absolute paths when multiple roots are configured")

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
            if resolved.is_file():
                return resolved, root
            if resolved.is_dir():
                raise ValueError("check_before_read accepts files only")
            break

        raise ValueError("Path is outside the allowed roots or is not a regular file")

    def check_before_read(
        self,
        paths: list[str],
        encoding: str | None = None,
        budget: int | None = None,
    ) -> dict[str, Any]:
        """Estimate selected file tokens before an agent reads them.

        This is advisory only: it returns no contents and does not intercept or
        block the agent's subsequent file-reading operation.
        """
        if not isinstance(paths, list) or not 1 <= len(paths) <= 100:
            raise ValueError("Provide between 1 and 100 file paths")
        if budget is not None and (
            isinstance(budget, bool) or not isinstance(budget, int) or budget <= 0
        ):
            raise ValueError("Budget must be a positive integer")

        selected = encoding or self.default_encoding
        if selected not in SUPPORTED_ENCODINGS:
            raise ValueError(f"Unsupported encoding: {selected}")
        counter = self.counter_factory(selected)

        files: list[dict[str, Any]] = []
        seen: set[Path] = set()
        total_tokens = 0
        counted = 0
        skipped = 0

        for raw_path in paths:
            try:
                target, root = self._resolve(raw_path)
                if target in seen:
                    files.append({
                        "path": self._display_path(target, root),
                        "status": "duplicate",
                        "counted": False,
                        "reason": "Already included in the total",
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
                    "path": raw_path if isinstance(raw_path, str) else repr(raw_path),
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
                "or intercept file-reading tools."
            ),
        }

    @staticmethod
    def _display_path(path: Path, root: Path) -> str:
        return path.relative_to(root).as_posix()


def create_mcp_server(
    roots: list[str | Path],
    *,
    default_encoding: str = "o200k_base",
    use_cache: bool = True,
    counter_factory: Callable[[str], TokenCounter] | None = None,
):
    """Create the stdio MCP server with only pre-read estimation tools."""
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
            "Before reading one or more project files, call check_before_read with "
            "the intended paths and optional token budget. Use its token estimates "
            "to decide which files to read. Then use the host's normal file-reading "
            "tools. This is advisory only and does not block or intercept reads. "
            "The server is read-only, returns counts and metadata only, and is "
            "restricted to the explicitly configured allowed roots."
        ),
        version=__version__,
    )

    @server.tool()
    def list_allowed_roots() -> dict[str, Any]:
        """List the directories TokenScope is allowed to inspect."""
        return service.list_allowed_roots()

    @server.tool()
    def check_before_read(
        paths: list[str],
        encoding: str | None = None,
        budget: int | None = None,
    ) -> dict[str, Any]:
        """Check token counts for selected files before reading them. Returns no file contents."""
        return service.check_before_read(paths, encoding, budget)

    return server
