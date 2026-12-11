from types import SimpleNamespace

import pytest

from tokenscope.claude_boundary_benchmark import (
    BENCHMARK_SAMPLES,
    benchmark_message_boundaries,
)


class RecordingMessages:
    def __init__(self):
        self.requests = []

    def count_tokens(self, **kwargs):
        self.requests.append(kwargs)
        return SimpleNamespace(input_tokens=len(self.requests) * 10)


class FakeClient:
    def __init__(self):
        self.messages = RecordingMessages()


def patch_counter(monkeypatch):
    monkeypatch.setattr(
        "tokenscope.claude_boundary_benchmark.create_tiktoken_counter",
        lambda encoding: lambda text: len(text.split()),
    )


def test_boundary_benchmark_compares_identical_payloads(monkeypatch):
    patch_counter(monkeypatch)
    client = FakeClient()
    result = benchmark_message_boundaries(client=client)

    assert result["sample_count"] == len(BENCHMARK_SAMPLES) == 6
    assert result["requests_per_model"] == 9
    assert result["request_count"] == 9
    assert len(client.messages.requests) == 9
    assert result["generation_performed"] is False

    requests = client.messages.requests
    separate_payload = "".join(
        request["messages"][0]["content"] for request in requests[:6]
    )
    multi_user = requests[6]["messages"]
    alternating = requests[7]["messages"]
    combined = requests[8]["messages"]
    assert len(multi_user) == 6
    assert [message["role"] for message in multi_user] == ["user"] * 6
    assert [message["role"] for message in alternating] == [
        "user", "assistant", "user", "assistant", "user", "assistant"
    ]
    assert len(combined) == 1 and combined[0]["role"] == "user"
    assert separate_payload == "".join(message["content"] for message in multi_user)
    assert separate_payload == "".join(message["content"] for message in alternating)
    assert separate_payload == combined[0]["content"]

    strategies = result["models"][0]["strategies"]
    assert strategies["separate_requests"]["claude_input_tokens"] == 210
    assert strategies["multi_user_messages_one_request"]["claude_input_tokens"] == 70
    assert strategies["alternating_roles_one_request"]["claude_input_tokens"] == 80
    assert strategies["single_concatenated_user_message"]["claude_input_tokens"] == 90
    assert result["models"][0]["deltas"] == {
        "multi_user_vs_separate_tokens": -140,
        "alternating_vs_multi_user_tokens": 10,
        "concatenated_vs_multi_user_tokens": 20,
    }


def test_boundary_benchmark_supports_multiple_models(monkeypatch):
    patch_counter(monkeypatch)
    client = FakeClient()
    result = benchmark_message_boundaries(
        models=["claude-opus-5-5", "claude-opus-4-8"], client=client
    )
    assert result["model_count"] == 2
    assert result["request_count"] == 18
    assert len(client.messages.requests) == 18
    assert {request["model"] for request in client.messages.requests} == {
        "claude-opus-5-5", "claude-opus-4-8"
    }


@pytest.mark.parametrize(
    "models",
    [[], ["same", "same"], ["one", "two", "three", "four"], ["", "valid"]],
)
def test_boundary_benchmark_rejects_invalid_models(models):
    with pytest.raises(ValueError):
        benchmark_message_boundaries(models=models, client=FakeClient())


def test_boundary_benchmark_rejects_unknown_encoding():
    with pytest.raises(ValueError, match="encoding"):
        benchmark_message_boundaries(encoding="unknown", client=FakeClient())
