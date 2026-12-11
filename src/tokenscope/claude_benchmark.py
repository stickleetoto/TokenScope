"""Synthetic, repeatable benchmark corpus for Claude token counting."""

from __future__ import annotations

from typing import Any

from .claude_api import _get_client, count_text_with_claude
from .tokenizers import OPENAI_ENCODINGS

BENCHMARK_SAMPLES: tuple[dict[str, str], ...] = (
    {
        "id": "korean",
        "category": "Korean prose",
        "text": (
            "인공지능은 단순히 질문에 답하는 도구를 넘어, 사람이 정보를 찾고 "
            "문제를 해결하는 방식을 바꾸고 있습니다. 좋은 소프트웨어는 복잡한 "
            "기능을 많이 제공하는 것보다 사용자가 실제로 겪는 불편을 정확하게 "
            "줄여 주는 데서 출발합니다. 작은 실험을 반복하고 결과를 기록하면 "
            "막연한 아이디어도 검증 가능한 기술로 발전할 수 있습니다."
        ),
    },
    {
        "id": "english",
        "category": "English prose",
        "text": (
            "Artificial intelligence is becoming more than a tool that answers questions. "
            "It is changing how people discover information, build software, and solve "
            "problems. Useful engineering starts by identifying a real source of friction, "
            "making a small improvement, and measuring whether that improvement helped. "
            "Repeated experiments turn vague ideas into evidence that can guide the next "
            "design decision."
        ),
    },
    {
        "id": "python",
        "category": "Python source code",
        "text": '''from dataclasses import dataclass

@dataclass(frozen=True)
class TokenResult:
    path: str
    tokens: int
    tokenizer: str

def summarize(results: list[TokenResult]) -> dict[str, int]:
    """Return file count and total tokens."""
    return {
        "files": len(results),
        "tokens": sum(item.tokens for item in results),
    }

if __name__ == "__main__":
    sample = [TokenResult("main.py", 128, "o200k_base")]
    print(summarize(sample))
''',
    },
    {
        "id": "json",
        "category": "JSON data",
        "text": '''{
  "project": "TokenScope",
  "version": "0.4.2",
  "analysis": {
    "files": 128,
    "total_tokens": 48230,
    "cache_hits": 117,
    "changed_files": 11
  },
  "settings": {
    "encoding": "o200k_base",
    "include_hidden": false,
    "max_file_size_bytes": 2097152
  },
  "status": "ready"
}''',
    },
    {
        "id": "markdown",
        "category": "Markdown documentation",
        "text": '''# TokenScope design notes

## Goals
- Inspect local files before sending context to an AI model.
- Keep source files on the user's device unless explicit API testing is requested.
- Reuse token counts when file content and tokenizer identity have not changed.

## Analysis flow
1. Discover eligible text files.
2. Read and hash each file.
3. Look up the tokenizer-specific result in SQLite.
4. Recalculate cache misses and update the report.

> Token counts are model-specific estimates. Message framing, system prompts,
> tools, and provider-side optimizations can change the final request count.
''',
    },
    {
        "id": "mixed",
        "category": "Mixed Unicode and symbols",
        "text": (
            "TokenScope / 토큰 분석 — version 0.4.2. "
            "Symbols: → ⇒ ≤ ≥ ≠ ∑ λ π. "
            "Emoji: 🧪 🚀 🤖 📦. "
            "Paths: src/tokenscope/claude_api.py and C:\\Projects\\Demo. "
            Data: {\\"ready\\": true, \\"count\\": 42}. "
            "The same input can tokenize differently across model families."
        ),
    },
)


def benchmark_claude(
    *,
    models: list[str] | None = None,
    encoding: str = "o200k_base",
    client: Any | None = None,
) -> dict[str, Any]:
    """Count a fixed synthetic corpus with one or more Claude models.

    The corpus is embedded in TokenScope; no local project files are read.
    """
    selected_models = ["claude-opus-5-5"] if models is None else models
    if not 1 <= len(selected_models) <= 3:
        raise ValueError("Choose between one and three Claude models")
    if len(set(selected_models)) != len(selected_models):
        raise ValueError("Claude model IDs must be unique")
    if any(not model.strip() for model in selected_models):
        raise ValueError("Claude model IDs cannot be empty")
    if encoding not in OPENAI_ENCODINGS.values():
        raise ValueError(f"Unsupported local encoding: {encoding}")

    api_client = _get_client(client)
    model_results: list[dict[str, Any]] = []
    for model in selected_models:
        sample_results = []
        for sample in BENCHMARK_SAMPLES:
            result = count_text_with_claude(
                sample["text"],
                label=sample["id"],
                model=model,
                encoding=encoding,
                client=api_client,
            )
            sample_results.append({
                "id": sample["id"],
                "category": sample["category"],
                "characters": result["characters"],
                "bytes": result["bytes"],
                "local_tokens": result["local_raw_text_tokens"],
                "claude_input_tokens": result["claude_input_tokens"],
                "difference_tokens": result["difference_tokens"],
                "difference_percent": result["difference_percent"],
            })

        local_total = sum(item["local_tokens"] for item in sample_results)
        claude_total = sum(item["claude_input_tokens"] for item in sample_results)
        difference = claude_total - local_total
        model_results.append({
            "model": model,
            "sample_count": len(sample_results),
            "request_count": len(sample_results),
            "local_encoding": encoding,
            "local_total_tokens": local_total,
            "claude_total_input_tokens": claude_total,
            "difference_tokens": difference,
            "difference_percent": difference / local_total * 100 if local_total else None,
            "samples": sample_results,
        })

    return {
        "tool": "TokenScope",
        "kind": "claude_synthetic_token_benchmark",
        "schema_version": 1,
        "sample_count": len(BENCHMARK_SAMPLES),
        "model_count": len(model_results),
        "request_count": sum(item["request_count"] for item in model_results),
        "system_prompt_included": False,
        "local_encoding": encoding,
        "models": model_results,
        "scope_note": (
            "Only TokenScope's built-in synthetic samples are sent. Each sample is "
            "counted as a separate user message. Claude input counts include message "
            "structure and possible Anthropic-added optimizations; local tiktoken counts "
            "cover sample text only. Aggregated differences are not a pure tokenizer "
            "comparison or billed-token estimate."
        ),
        "generation_performed": False,
    }
