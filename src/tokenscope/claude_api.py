"""Claude API token-count comparison for one local text file."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .scanner import ProjectScanner
from .tokenizers import create_tiktoken_counter


def count_file_with_claude(
    path: str | Path,
    *,
    model: str = "claude-opus-5-5",
    encoding: str = "o200k_base",
    system: str | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    """Compare a local raw-text estimate with Anthropic's official count API.

    The API receives the file text as one user message. It does not generate a
    completion. The local count excludes message framing and any system prompt.
    """
    if not model.strip():
        raise ValueError("Claude model ID cannot be empty")

    text = ProjectScanner(lambda _: 0, use_cache=False).read_text_file(path)
    local_tokens = create_tiktoken_counter(encoding)(text)

    if client is None:
        try:
            from anthropic import Anthropic
        except ImportError as exc:
            raise RuntimeError(
                "Claude API support is optional. Install it with: "
                "python -m pip install -e \".[claude]\""
            ) from exc
        # The SDK reads ANTHROPIC_API_KEY from the environment by default.
        client = Anthropic()

    request: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": text}],
    }
    if system is not None:
        request["system"] = system
    response = client.messages.count_tokens(**request)
    claude_tokens = int(response.input_tokens)
    if claude_tokens < 0:
        raise ValueError("Anthropic returned a negative token count")

    difference = claude_tokens - local_tokens
    difference_percent = difference / local_tokens * 100 if local_tokens else None
    return {
        "tool": "TokenScope",
        "kind": "claude_token_count_comparison",
        "file": Path(path).name,
        "model": model,
        "local_encoding": encoding,
        "local_raw_text_tokens": local_tokens,
        "claude_input_tokens": claude_tokens,
        "difference_tokens": difference,
        "difference_percent": difference_percent,
        "characters": len(text),
        "bytes": len(text.encode("utf-8")),
        "system_prompt_included": system is not None,
        "scope_note": (
            "Claude input_tokens includes the user-message structure and optional "
            "system prompt. The local tokenizer count covers raw file text only; "
            "the difference is not a pure tokenizer-vocabulary comparison."
        ),
        "generation_performed": False,
    }
