"""Minimal read-only MCP server for pre-read token estimates."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import __version__
from .fitting import fit_lines
from .preflight import assess_budget, read_plan, select_lines, validate_ranges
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
        ranges: dict[str, list[int]] | None = None,
        compact: bool = False,
        plan: bool = False,
        fit: bool = False,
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

        if fit and (budget is None or len(paths) != 1 or plan):
            raise ValueError("fit requires one path, a budget and plan=false")
        if plan and budget is None:
            raise ValueError("A read plan requires a budget")
        selections = validate_ranges(paths, ranges)
        selected = encoding or self.default_encoding
        if selected not in SUPPORTED_ENCODINGS:
            raise ValueError(f"Unsupported encoding: {selected}")
        counter = self.counter_factory(selected)

        suggestion = None
        files: list[dict[str, Any]] = []
        scanner = ProjectScanner(counter, use_cache=self.use_cache)
        seen: dict[Path, tuple[int, int] | None] = {}
        total_tokens = 0
        counted = 0
        skipped = 0

        for raw_path in paths:
            try:
                target, root = self._resolve(raw_path)
                location: dict[str, Any] = {"path": target.relative_to(root).as_posix()}
                if len(self.roots) > 1:
                    location["root_index"] = self.roots.index(root)
                bounds = selections.get(raw_path)
                if target in seen:
                    if seen[target] != bounds:
                        raise ValueError("Conflicting selections for the same file")
                    files.append({
                        **location,
                        "status": "duplicate",
                        "counted": False,
                        "reason": "Already included in the total",
                    })
                    continue

                row = location | self._estimate_file(
                    scanner, target, root, bounds, budget if fit else None
                )
                if fit:
                    suggestion = row.pop("fit")
                seen[target] = bounds
                total_tokens += row["tokens"]
                counted += 1
                files.append(row)
            except (OSError, ValueError, RuntimeError) as exc:
                skipped += 1
                files.append({
                    "path": raw_path if isinstance(raw_path, str) else repr(raw_path),
                    "status": "skipped",
                    "counted": False,
                    "reason": str(exc),
                })

        decision, budget_result = assess_budget(total_tokens, budget, skipped == 0)
        result: dict[str, Any] = {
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
        }
        if fit:
            result["fit"] = suggestion
        if plan and budget is not None:
            result["plan"] = None if skipped else read_plan(files, budget)
        if compact:
            result["files"] = [
                {k: v for k, v in row.items() if k in ("path", "root_index", "tokens", "lines")}
                if row["counted"] else row
                for row in files
            ]
        else:
            result["scope_note"] = SCOPE_NOTE
            result["read_policy"] = (
                "Estimate only. This tool does not return file contents, block reads, "
                "or intercept file-reading tools."
            )
        return result

    @staticmethod
    def _estimate_file(
        scanner: ProjectScanner, target: Path, root: Path, bounds: tuple[int, int] | None,
        fit_budget: int | None,
    ) -> dict[str, Any]:
        if any(
            part in scanner.config.ignored_directories
            for part in target.relative_to(root).parts[:-1]
        ):
            raise ValueError("Directory excluded by default scan policy")
        row: dict[str, Any] = {
            "status": "counted",
            "counted": True,
        }
        if bounds is not None or fit_budget is not None:
            # Keep the estimate and its suggested prefix on the same snapshot.
            text = scanner.read_text_file(target)
            first = 1
            if bounds is not None:
                first = bounds[0]
                text, last = select_lines(text, *bounds)
                row["lines"] = [first, last]
            if fit_budget is not None:
                row["tokens"], row["fit"] = fit_lines(
                    text, fit_budget, scanner.token_counter, first_line=first
                )
            else:
                row["tokens"] = max(0, int(scanner.token_counter(text)))
            row.update(characters=len(text), bytes=len(text.encode("utf-8")), cache_hit=False)
        else:
            summary = scanner.scan_file(target)
            if not summary.files:
                reason = (
                    summary.warnings[0]
                    if summary.warnings else "File skipped by default scan policy"
                )
                raise ValueError(reason)
            item = summary.files[0]
            row.update(
                tokens=item.token_count,
                characters=item.character_count,
                bytes=item.size_bytes,
                cache_hit=summary.cache_hits > 0,
            )
        return row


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
        from pydantic import StrictBool, StrictInt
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
        budget: StrictInt | None = None,
        ranges: dict[str, list[StrictInt]] | None = None,
        compact: StrictBool = False,
        plan: StrictBool = False,
        fit: StrictBool = False,
    ) -> dict[str, Any]:
        """Estimate text tokens only. ranges uses 1-based inclusive [start,end]. With budget,
        choose plan (0-based path indexes) or fit (one file, whole-line prefix).
        Incomplete totals are lower bounds. No contents.
        """
        return service.check_before_read(paths, encoding, budget, ranges, compact, plan, fit)

    return server
