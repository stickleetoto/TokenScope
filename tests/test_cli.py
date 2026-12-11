import json

import pytest

from tokenscope import cli
from tokenscope.__main__ import main
from tokenscope.scanner import ProjectScanner
from tokenscope.tokenizers import TokenizerUnavailable


@pytest.fixture(autouse=True)
def counter(monkeypatch):
    monkeypatch.setattr(cli, 'create_tiktoken_counter', lambda name: lambda s: len(s.split()))


def test_file_json(tmp_path, capsys):
    path = tmp_path / 'hello.txt'
    path.write_text('one two three')
    assert main(['scan', str(path), '--json', '--budget', '2']) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['totals']['tokens'] == 3
    assert result['files'][0]['path'] == 'hello.txt'
    assert result['budget']['excess'] == 1


def test_folder_text(tmp_path, capsys):
    (tmp_path / 'a.py').write_text('one two')
    (tmp_path / '.env').write_text('ignored')
    assert main(['scan', str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert '2 tokens in 1 files' in out
    assert '.env' not in out


def test_budget_failure(tmp_path, capsys):
    (tmp_path / 'a.py').write_text('one two')
    assert main(['scan', str(tmp_path), '--budget', '1', '--fail-over-budget', '--json']) == 3
    assert json.loads(capsys.readouterr().out)['budget']['excess'] == 1
    assert main(['scan', str(tmp_path), '--budget', '2', '--fail-over-budget']) == 0


@pytest.mark.parametrize('name,content', [('.env', b'key=secret'), ('a.bin', b'a'), ('a.txt', b'\x00')])
def test_explicit_skipped_file(tmp_path, capsys, name, content):
    p = tmp_path / name
    p.write_bytes(content)
    assert main(['scan', str(p), '--json']) == 1
    assert json.loads(capsys.readouterr().out)['totals']['files'] == 0


def test_missing_path(tmp_path, capsys):
    assert main(['scan', str(tmp_path / 'absent')]) == 1
    assert 'Not a regular' in capsys.readouterr().err


@pytest.mark.parametrize('args', [['--budget', '0'], ['--fail-over-budget'],
                                   ['--encoding', 'bad'], ['--budget', 'bad']])
def test_bad_arguments(tmp_path, args):
    with pytest.raises(SystemExit) as exc:
        main(['scan', str(tmp_path), *args])
    assert exc.value.code == 2


def test_local_tokenizer(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, 'create_huggingface_counter', lambda p: lambda text: 7)
    (tmp_path / 'a.txt').write_text('abc')
    assert main(['scan', str(tmp_path / 'a.txt'), '--tokenizer-json', 'tokenizer.json', '--json']) == 0
    assert json.loads(capsys.readouterr().out)['totals']['tokens'] == 7


def test_tokenizer_error(tmp_path, monkeypatch, capsys):
    def unavailable(name):
        raise TokenizerUnavailable('missing vocabulary')
    monkeypatch.setattr(cli, 'create_tiktoken_counter', unavailable)
    assert main(['scan', str(tmp_path)]) == 1
    assert 'missing vocabulary' in capsys.readouterr().err


def test_single_file_size_limit(tmp_path):
    p = tmp_path / 'big.txt'
    p.write_bytes(b'x' * (2 * 1024 * 1024 + 1))
    result = ProjectScanner(len).scan_file(p)
    assert result.file_count == 0 and result.skipped_files == 1


def test_help_and_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(['--help'])
    assert exc.value.code == 0
    assert 'scan' in capsys.readouterr().out
    with pytest.raises(SystemExit) as exc:
        main(['--version'])
    assert exc.value.code == 0
    assert '0.4.3' in capsys.readouterr().out


def test_claude_benchmark_cli_requires_consent(monkeypatch, capsys):
    called = []
    monkeypatch.setattr(cli, "benchmark_claude", lambda **kwargs: called.append(kwargs))
    result = cli.run_cli(["claude-benchmark"])
    assert result == 2
    assert not called
    assert "--send-to-anthropic" in capsys.readouterr().err


def test_claude_benchmark_cli_json(monkeypatch, capsys):
    expected = {
        "kind": "claude_synthetic_token_benchmark",
        "sample_count": 6,
        "request_count": 6,
        "models": [],
    }
    called = []
    def fake_benchmark(**kwargs):
        called.append(kwargs)
        return expected
    monkeypatch.setattr(cli, "benchmark_claude", fake_benchmark)
    result = cli.run_cli([
        "claude-benchmark", "--model", "claude-opus-5-5",
        "--encoding", "o200k_base", "--send-to-anthropic", "--json",
    ])
    assert result == 0
    assert called == [{"models": ["claude-opus-5-5"], "encoding": "o200k_base"}]
    assert '"sample_count": 6' in capsys.readouterr().out


def test_claude_boundary_benchmark_cli_requires_consent(monkeypatch, capsys):
    called = []
    monkeypatch.setattr(
        cli, "benchmark_message_boundaries", lambda **kwargs: called.append(kwargs)
    )
    result = cli.run_cli(["claude-boundary-benchmark"])
    assert result == 2
    assert not called
    assert "--send-to-anthropic" in capsys.readouterr().err


def test_claude_boundary_benchmark_cli_json(monkeypatch, capsys):
    expected = {
        "kind": "claude_message_boundary_benchmark",
        "request_count": 9,
        "models": [],
    }
    called = []

    def fake_benchmark(**kwargs):
        called.append(kwargs)
        return expected

    monkeypatch.setattr(cli, "benchmark_message_boundaries", fake_benchmark)
    result = cli.run_cli([
        "claude-boundary-benchmark", "--model", "claude-opus-5-5",
        "--encoding", "o200k_base", "--send-to-anthropic", "--json",
    ])
    assert result == 0
    assert called == [{"models": ["claude-opus-5-5"], "encoding": "o200k_base"}]
    assert '"request_count": 9' in capsys.readouterr().out
