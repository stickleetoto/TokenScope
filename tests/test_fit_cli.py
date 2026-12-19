import json
from pathlib import Path

import pytest

from tokenscope import cli
from tokenscope.__main__ import main


@pytest.fixture
def path(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "create_tiktoken_counter", lambda _: len)
    sample = tmp_path / "sample.py"
    sample.write_bytes(b"abc\r\nsecret\nend")
    return str(sample)


def test_fit_json_and_resume(path, capsys):
    args = ["fit", path, "--budget", "8", "--json"]
    assert main(args) == 0
    out = capsys.readouterr().out
    result = json.loads(out)
    assert result["fit"]["lines"] == [1, 1]
    assert result["fit"]["tokens"] == 5
    assert "secret" not in out
    assert main([*args, "--start", str(result["fit"]["next_line"])]) == 0
    follow = json.loads(capsys.readouterr().out)
    assert follow["fit"]["lines"] == [2, 2]
    assert follow["fit"]["next_line"] == 3


def test_fit_text_clips_to_selected_end(path, capsys):
    assert main(["fit", path, "--budget", "8", "--start", "2", "--end", "2"]) == 0
    out = capsys.readouterr().out
    assert "2-2" in out and "7 tokens" in out and "secret" not in out


def test_no_fit_exit_code(path, capsys):
    assert main(["fit", path, "--budget", "4", "--json"]) == 3
    assert json.loads(capsys.readouterr().out)["fit"]["first_line_tokens"] == 5


def test_handles_empty_file(path, capsys):
    open_path = Path(path)
    open_path.write_bytes(b"")
    assert main(["fit", path, "--budget", "4"]) == 0
    assert "empty" in capsys.readouterr().out.lower()


@pytest.mark.parametrize("args", [[], ["--budget", "0"], ["--budget", "1", "--start", "0"],
                                  ["--budget", "1", "--start", "4", "--end", "3"]])
def test_cli_argument_errors(path, args):
    with pytest.raises(SystemExit) as exc:
        main(["fit", path, *args])
    assert exc.value.code == 2


def test_exclusions_and_range_errors(path, capsys):
    hidden = Path(path).with_name(".env")
    hidden.write_text("invisible")
    assert main(["fit", str(hidden), "--budget", "5"]) == 1
    assert "invisible" not in capsys.readouterr().err
    assert main(["fit", path, "--budget", "5", "--start", "9"]) == 1
    assert "beyond" in capsys.readouterr().err
