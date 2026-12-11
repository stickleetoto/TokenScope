"""Benchmark request and message-boundary effects for Claude token counting."""

from __future__ import annotations

from typing import Any

from .claude_api import _get_client
from .claude_benchmark import BENCHMARK_SAMPLES
from .tokenizers import OPENAI_ENCODINGS, create_tiktoken_counter

BOUNDARY_MARKER = "\n\n--- TokenScope sample boundary: {id} ---\n\n"


def _measure(api_client: Any, model: str, messages: list[dict[str, str]]) -> int:
    response = api_client.messages.count_tokens(model=model, messages=messages)
    count = int(response.input_tokens)
    if count < 0:
        raise ValueError("Anthropic returned a negative token count")
    return count


def _comparison(api_tokens: int, local_tokens: int, requests: int, messages: int) -> dict[str, Any]:
    difference = api_tokens - local_tokens
    return {
        "claude_input_tokens": api_tokens,
        "local_tokens": local_tokens,
        "difference_tokens": difference,
        "difference_percent": difference / local_tokens * 100 if local_tokens else None,
        "api_requests": requests,
        "message_count": messages,
    }


def benchmark_message_boundaries(
    *,
    models: list[str] | None = None,
    encoding: str = "o200k_base",
    client: Any | None = None,
) -> dict[str, Any]:
    """Compare six separate requests, one multi-user request, and one joined message.

    An additional alternating-role request is included to distinguish consecutive
    same-role messages (which Anthropic combines into one turn) from actual turns.
    All strategies carry the same text payload, including explicit sample separators.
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

    counter = create_tiktoken_counter(encoding)
    segments = [
        sample["text"] + (
            BOUNDARY_MARKER.format(id=BENCHMARK_SAMPLES[index + 1]["id"])
            if index < len(BENCHMARK_SAMPLES) - 1 else ""
        )
        for index, sample in enumerate(BENCHMARK_SAMPLES)
    ]
    combined_text = "".join(segments)
    local_segment_sum = sum(counter(segment) for segment in segments)
    local_combined = counter(combined_text)
    api_client = _get_client(client)

    model_results: list[dict[str, Any]] = []
    for model in selected_models:
        # A: one API request per sample, each with a single user message.
        separate_counts = [
            _measure(api_client, model, [{"role": "user", "content": segment}])
            for segment in segments
        ]
        separate_total = sum(separate_counts)

        # B: six consecutive user messages in one request. Anthropic documents
        # that consecutive same-role messages are combined into a single turn.
        user_messages = [
            {"role": "user", "content": segment} for segment in segments
        ]
        multi_user_total = _measure(api_client, model, user_messages)

        # Diagnostic control: alternate roles to create six distinct turns.
        alternating_messages = [
            {
                "role": "user" if index % 2 == 0 else "assistant",
                "content": segment,
            }
            for index, segment in enumerate(segments)
        ]
        alternating_total = _measure(api_client, model, alternating_messages)

        # C: identical text payload in one user message.
        combined_total = _measure(
            api_client, model, [{"role": "user", "content": combined_text}]
        )

        model_results.append({
            "model": model,
            "local_encoding": encoding,
            "payload": {
                "sample_count": len(BENCHMARK_SAMPLES),
                "characters": len(combined_text),
                "bytes": len(combined_text.encode("utf-8")),
                "local_segment_token_sum": local_segment_sum,
                "local_combined_message_tokens": local_combined,
                "same_text_payload_across_strategies": True,
                "separator": "Explicit TokenScope sample-boundary marker",
            },
            "strategies": {
                "separate_requests": _comparison(
                    separate_total, local_segment_sum, len(segments), len(segments)
                ),
                "multi_user_messages_one_request": {
                    **_comparison(
                        multi_user_total, local_segment_sum, 1, len(user_messages)
                    ),
                    "turn_semantics": (
                        "Six consecutive user messages; Anthropic combines consecutive "
                        "same-role messages into one turn."
                    ),
                },
                "alternating_roles_one_request": {
                    **_comparison(
                        alternating_total, local_segment_sum, 1, len(alternating_messages)
                    ),
                    "turn_semantics": "Six alternating user/assistant messages.",
                },
                "single_concatenated_user_message": _comparison(
                    combined_total, local_combined, 1, 1
                ),
            },
            "deltas": {
                "multi_user_vs_separate_tokens": multi_user_total - separate_total,
                "alternating_vs_multi_user_tokens": alternating_total - multi_user_total,
                "concatenated_vs_multi_user_tokens": combined_total - multi_user_total,
            },
        })

    return {
        "tool": "TokenScope",
        "kind": "claude_message_boundary_benchmark",
        "schema_version": 1,
        "sample_count": len(BENCHMARK_SAMPLES),
        "model_count": len(model_results),
        "requests_per_model": len(segments) + 3,
        "request_count": (len(segments) + 3) * len(model_results),
        "strategies": [
            "separate_requests",
            "multi_user_messages_one_request",
            "alternating_roles_one_request",
            "single_concatenated_user_message",
        ],
        "system_prompt_included": False,
        "generation_performed": False,
        "models": model_results,
        "scope_note": (
            "Only built-in synthetic samples are sent. No local files are read and no "
            "model response is generated. Every strategy carries the same concatenated "
            "text payload with explicit sample separators. The multi-user strategy uses "
            "consecutive user messages, which Anthropic combines into one turn; the "
            "alternating-role control creates distinct turns. Separate-request totals "
            "sum independent count_tokens responses. Local tiktoken counts are text-only "
            "baselines; Claude counts include API message framing. Differences are not "
            "pure tokenizer-vocabulary measurements or billed-token estimates."
        ),
    }
