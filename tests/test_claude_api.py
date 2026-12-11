from types import SimpleNamespace

import pytest

from tokenscope import cli
from tokenscope.claude_api import count_file_with_claude


class FakeMessages:
    def __init__(self, tokens=14):
        self.tokens = tokens
        self.request = None

    def count_tokens(self, **kwargs):
        self.request = kwargs
        return SimpleNamespace(input_tokens=self.tokens)


class FakeClient:
    def __init__(self, tokens=14):
        self.messages = FakeMessages(tokens)


def patch_local_counter(monkeypatch, tokens=3):
    monkeypatch.setattr(
        "tokenscope.claude_api.create_tiktoken_counter",
        lambda encoding: lambda text: tokens,
    )


def test_claude_count_calls_count_tokens_only(tmp_path, monkeypatch):
    file = tmp_path / "sample.py"
    file.write_text("print('hello')", encoding="utf-8")
    patch_local_counter(monkeypatch)
    client = FakeClient(8)
    result = count_file_with_claude(
        file, model="claude-opus-5-5", encoding="o200k_base",
        system="You are a reviewer.", client=client,
    )
    assert result["claude_input_tokens"] == 8
    assert result["local_raw_text_tokens"] == 3
    assert result["difference_tokens"] == 5
    assert result["system_prompt_included"] is True
    assert result["generation_performed"] is False
    assert client.messages.request == {
        "model": "claude-opus-5-5",
        "messages": [{"role": "user", "content": "print('hello')"}],
        "system": "You are a reviewer.",
    }


def test_claude_count_without_system(tmp_path, monkeypatch):
    file = tmp_path / "sample.txt"
    file.write_text("hello")
    patch_local_counter(monkeypatch, 1)
    client = FakeClient(2)
    result = count_file_with_claude(file, client=client)
    assert result["difference_percent"] == 100.0
    assert "system" not in client.messages.request


def test_claude_count_rejects_sensitive_files(tmp_path, monkeypatch):
    secret = tmp_path / ".env"
    secret.write_text("ANTHROPIC_API_KEY=not-a-real-key")
    patch_local_counter(monkeypatch)
    client = FakeClient()
    with pytest.raises(ValueError, match="excluded"):
        count_file_with_claude(secret, client=client)
    assert client.messages.request is None


def test_claude_count_rejects_large_file(tmp_path, monkeypatch):
    file = tmp_path / "large.txt"
    file.write_bytes(b"x" * (2 * 1024 * 1024 + 1))
    patch_local_counter(monkeypatch)
    client = FakeClient()
    with pytest.raises(ValueError, match="limit"):
        count_file_with_claude(file, client=client)
    assert client.messages.request is None


def test_claude_count_rejects_empty_model(tmp_path, monkeypatch):
    file = tmp_path / "sample.txt"
    file.write_text("hello")
    patch_local_counter(monkeypatch)
    with pytest.raises(ValueError, match="model"):
        count_file_with_claude(file, model=" ", client=FakeClient())


def test_claude_count_cli_requires_explicit_consent(tmp_path, monkeypatch, capsys):
    file = tmp_path / "sample.txt"
    file.write_text("hello")
    called = []
    monkeypatch.setattr(cli, "count_file_with_claude", lambda *a, **kw: called.append(True))
    result = cli.run_cli(["claude-count", str(file)])
    assert result == 2
    assert not called
    assert "--send-to-anthropic" in capsys.readouterr().err


def test_claude_count_cli_json(tmp_path, monkeypatch, capsys):
    file = tmp_path / "sample.txt"
    file.write_text("hello")
    expected = {
        "file": "sample.txt",
        "model": "claude-opus-5-5",
        "claude_input_tokens": 2,
        "local_raw_text_tokens": 1,
        "difference_tokens": 1,
        "difference_percent": 100.0,
    }
    monkeypatch.setattr(cli, "count_file_with_claude", lambda *a, **kw: expected)
    result = cli.run_cli([
        "claude-count", str(file), "--send-to-anthropic", "--json"
    ])
    assert result == 0
    assert '"claude_input_tokens": 2' in capsys.readouterr().out


def test_claude_count_cli_api_error(tmp_path, monkeypatch, capsys):
    file = tmp_path / "sample.txt"
    file.write_text("hello")

    def fail(*args, **kwargs):
        raise RuntimeError("authentication failed")

    monkeypatch.setattr(cli, "count_file_with_claude", fail)
    result = cli.run_cli(["claude-count", str(file), "--send-to-anthropic"])
    assert result == 1
    assert "authentication failed" in capsys.readouterr().err


def test_claude_count_reports_system_prompt_local_baseline(tmp_path, monkeypatch):
    file = tmp_path / "sample.txt"
    file.write_text("body")
    calls = []

    def counter(text):
        calls.append(text)
        return len(text.split())

    monkeypatch.setattr("tokenscope.claude_api.create_tiktoken_counter", lambda _: counter)
    client = FakeClient(10)
    result = count_file_with_claude(
        file, system="be concise", client=client
    )
    assert result["local_raw_text_tokens"] == 1
    assert result["local_system_prompt_tokens"] == 2
    assert result["local_text_plus_system_tokens"] == 3
    assert result["difference_vs_text_plus_system_tokens"] == 7
    assert result["difference_vs_text_plus_system_percent"] == pytest.approx(233.333333)
