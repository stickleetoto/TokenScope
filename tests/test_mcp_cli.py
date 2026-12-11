import pytest

from tokenscope import cli


def test_mcp_cli_parser_requires_root():
    parser = cli.build_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["mcp"])
    assert exc.value.code == 2


def test_mcp_cli_accepts_root_and_options(tmp_path):
    args = cli.build_parser().parse_args([
        "mcp", "--root", str(tmp_path), "--encoding", "cl100k_base", "--no-cache"
    ])
    assert args.command == "mcp"
    assert args.root == [tmp_path]
    assert args.encoding == "cl100k_base"
    assert args.no_cache is True
