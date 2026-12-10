"""Tokenizer adapters.

Token counts are meaningful only for the selected tokenizer. This module keeps
that choice explicit instead of pretending every model shares one vocabulary.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


TokenCounter = Callable[[str], int]


def _cache_identity(counter: TokenCounter, package: str, identity: str) -> None:
    try:
        package_version = version(package)
    except PackageNotFoundError:
        return
    setattr(counter, "cache_key", f"raw-utf8-v1:{package}:{package_version}:{identity}")


class TokenizerUnavailable(RuntimeError):
    """Raised when a selected tokenizer cannot be loaded."""


OPENAI_ENCODINGS: dict[str, str] = {
    "OpenAI o200k_base (GPT-4o family)": "o200k_base",
    "OpenAI cl100k_base (GPT-4 / GPT-3.5 family)": "cl100k_base",
    "OpenAI p50k_base (legacy Codex)": "p50k_base",
}


def create_tiktoken_counter(encoding_name: str) -> TokenCounter:
    """Create a counter for a named tiktoken encoding."""

    try:
        import tiktoken
    except ImportError as exc:  # pragma: no cover - depends on optional runtime install
        raise TokenizerUnavailable(
            "tiktoken is not installed. Run: python -m pip install tiktoken"
        ) from exc

    try:
        encoding = tiktoken.get_encoding(encoding_name)
    except Exception as exc:  # tiktoken raises different errors for unknown encodings/cache
        raise TokenizerUnavailable(
            f"Could not load tiktoken encoding '{encoding_name}': {exc}"
        ) from exc

    def count(text: str) -> int:
        # Treat token-looking strings in source files as ordinary source text.
        return len(encoding.encode(text, disallowed_special=()))

    _cache_identity(count, "tiktoken", encoding_name)
    return count


def create_huggingface_counter(tokenizer_json: str | Path) -> TokenCounter:
    """Load a local Hugging Face tokenizer.json without contacting a model API."""

    path = Path(tokenizer_json).expanduser().resolve()
    if not path.is_file():
        raise TokenizerUnavailable(f"Tokenizer file does not exist: {path}")

    try:
        from tokenizers import Tokenizer
    except ImportError as exc:  # pragma: no cover - depends on optional runtime install
        raise TokenizerUnavailable(
            "Hugging Face tokenizers is not installed. Run: "
            "python -m pip install 'tokenscope[huggingface]'"
        ) from exc

    try:
        tokenizer = Tokenizer.from_file(str(path))
    except Exception as exc:
        raise TokenizerUnavailable(f"Could not load tokenizer.json: {exc}") from exc

    def count(text: str) -> int:
        return len(tokenizer.encode(text, add_special_tokens=False).ids)

    try:
        serialized = tokenizer.to_str()
        if isinstance(serialized, str):
            digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
            _cache_identity(count, "tokenizers", digest)
    except (AttributeError, RuntimeError, ValueError):
        pass  # Cannot establish a stable tokenizer identity: do not cache.
    return count
