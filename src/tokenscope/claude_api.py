"""Claude API token-count comparisons using Anthropic's official count endpoint."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .scanner import ProjectScanner
from .tokenizers import create_tiktoken_counter


def _get_client(client: Any | None = None) -> Any:
    if client is not None:
        return client
    try:
        from anthropic import Anthropic
    except ImportError as exc:
        raise RuntimeError(
            "Claude API support is optional. Install it with: "
            "python -m pip install -e \".[claude]\""
        ) from exc
    # The SDK reads ANTHROPIC_API_KEY from the environment by default.
    return Anthropic()


def count_text_with_claude(
    text: str,
    *,
    label: str = "text",
    model: str = "claude-opus-5-5",
    encoding: str = "o200k_base",
    system: str | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    """Count text with Claude and compare it with a local tokenizer.

    Anthropic's count includes message framing and optional system text.
    Local counts are content-only estimates, not an exact replica of API input.
    """
    if not model.strip():
        raise ValueError("Claude model ID cannot be empty")

    local_counter = create_tiktoken_counter(encoding)
    local_text_tokens = local_counter(text)
    local_system_tokens = local_counter(system) if system else 0
    local_combined_tokens = (
        local_counter(system + "\n" + text) if system else local_text_tokens
    )

    request: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": text}],
    }
    if system is not None:
        request["system"] = system

    response = _get_client(client).messages.count_tokens(**request)
    claude_tokens = int(response.input_tokens)
    if claude_tokens < 0:
        raise ValueError("Anthropic returned a negative token count")

    raw_difference = claude_tokens - local_text_tokens
    combined_difference = claude_tokens - local_combined_tokens
    raw_percent = (
        raw_difference / local_text_tokens * 100 if local_text_tokens else None
    )
    combined_percent = (
        combined_difference / local_combined_tokens * 100
        if local_combined_tokens else None
    )
    return {
        "label": label,
        "model": model,
        "local_encoding": encoding,
        "local_raw_text_tokens": local_text_tokens,
        "local_system_prompt_tokens": local_system_tokens,
        "local_text_plus_system_tokens": local_combined_tokens,
        "claude_input_tokens": claude_tokens,
        "difference_tokens": raw_difference,
        "difference_percent": raw_percent,
        "difference_vs_text_plus_system_tokens": combined_difference,
        "difference_vs_text_plus_system_percent": combined_percent,
        "characters": len(text),
        "bytes": len(text.encode("utf-8")),
        "system_prompt_included": system is not None,
        "generation_performed": False,
        "scope_note": (
            "Claude input_tokens counts the submitted message, optional system prompt, "
            "and Anthropic-added input optimizations. Local tiktoken values count text "
            "only. Differences are workload comparisons, not a pure tokenizer-only "
            "measurement or a billed-token estimate."
        ),
    }


def count_file_with_claude(
    path: str | Path,
    *,
    model: str = "claude-opus-5-5",
    encoding: str = "o200k_base",
    system: str | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    """Compare a local raw-text estimate with Anthropic's official count API."""
    text = ProjectScanner(lambda _: 0, use_cache=False).read_text_file(path)
    result = count_text_with_claude(
        text,
        label=Path(path).name,
        model=model,
        encoding=encoding,
        system=system,
        client=client,
    )
    result.update({
        "tool": "TokenScope",
        "kind": "claude_token_count_comparison",
        "file": Path(path).name,
    })
    return result
