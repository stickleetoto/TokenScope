from types import SimpleNamespace

import pytest

from tokenscope.claude_benchmark import BENCHMARK_SAMPLES, benchmark_claude


class SequenceMessages:
    def __init__(self):
        self.requests = []

    def count_tokens(self, **kwargs):
        self.requests.append(kwargs)
        return SimpleNamespace(input_tokens=len(self.requests) * 10)


class FakeClient:
    def __init__(self):
        self.messages = SequenceMessages()


def patch_counter(monkeypatch):
    monkeypatch.setattr(
        "tokenscope.claude_api.create_tiktoken_counter",
        lambda encoding: lambda text: len(text.split()),
    )


def test_benchmark_uses_synthetic_samples_and_reuses_client(monkeypatch):
    patch_counter(monkeypatch)
    client = FakeClient()
    result = benchmark_claude(client=client)
    assert result["sample_count"] == len(BENCHMARK_SAMPLES) == 6
    assert result["request_count"] == 6
    assert len(client.messages.requests) == 6
    assert result["generation_performed"] is False
    assert result["models"][0]["model"] == "claude-opus-5-5"
    assert all("content" in request["messages"][0] for request in client.messages.requests)
    assert all("system" not in request for request in client.messages.requests)
    assert all(sample["id"] in {item["id"] for item in result["models"][0]["samples"]}
               for sample in BENCHMARK_SAMPLES)


def test_benchmark_supports_multiple_models(monkeypatch):
    patch_counter(monkeypatch)
    client = FakeClient()
    result = benchmark_claude(
        models=["claude-opus-5-5", "claude-sonnet-4-6"], client=client
    )
    assert result["model_count"] == 2
    assert result["request_count"] == 12
    assert len(client.messages.requests) == 12


@pytest.mark.parametrize(
    "models",
    [[], ["model"] * 2, ["one", "two", "three", "four"], ["", "valid"]],
)
def test_benchmark_rejects_invalid_model_lists(models):
    with pytest.raises(ValueError):
        benchmark_claude(models=models, client=FakeClient())


def test_benchmark_rejects_unknown_encoding():
    with pytest.raises(ValueError, match="encoding"):
        benchmark_claude(encoding="unknown", client=FakeClient())


def test_benchmark_has_no_local_file_dependency(monkeypatch):
    patch_counter(monkeypatch)
    result = benchmark_claude(client=FakeClient())
    assert result["kind"] == "claude_synthetic_token_benchmark"
    assert result["request_count"] == 6
