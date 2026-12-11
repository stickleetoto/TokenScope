from pathlib import Path

import pytest

from tokenscope.mcp_server import TokenScopeMCPService


def counter_factory(name):
    def count(text):
        return len(text.split()) if name == "o200k_base" else len(text)
    count.cache_key = f"test:{name}"
    return count


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "main.py").write_text("one two three", encoding="utf-8")
    (root / "README.md").write_text("hello world", encoding="utf-8")
    (root / ".env").write_text("SECRET=not-for-tools", encoding="utf-8")
    return root


def service(root, *roots):
    return TokenScopeMCPService(
        [root, *roots], counter_factory=counter_factory, use_cache=False
    )


def test_lists_explicit_roots(workspace):
    result = service(workspace).list_allowed_roots()
    assert result["ok"] is True
    assert result["roots"][0]["path"] == str(workspace.resolve())
    assert result["relative_paths_allowed"] is True


def test_estimates_file_without_returning_content(workspace):
    result = service(workspace).estimate_file_tokens("main.py")
    assert result["tokens"] == 3
    assert result["path"] == "main.py"
    assert "one two three" not in str(result)
    assert "content" not in result


def test_project_summary_and_top_files(workspace):
    result = service(workspace).estimate_project_tokens(".", top_files=1)
    assert result["total_tokens"] == 5
    assert result["file_count"] == 2
    assert len(result["top_files"]) == 1
    assert result["top_files"][0]["path"] == "main.py"


def test_encoding_override(workspace):
    result = service(workspace).estimate_file_tokens("main.py", "cl100k_base")
    assert result["tokens"] == len("one two three")
    assert result["tokenizer"] == "cl100k_base"


def test_rejects_path_escape(workspace, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("private")
    with pytest.raises(ValueError, match="outside"):
        service(workspace).estimate_file_tokens("../outside.txt")
    with pytest.raises(ValueError, match="outside"):
        service(workspace).estimate_file_tokens(str(outside))


def test_rejects_symlinks(workspace, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("private")
    link = workspace / "link.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation is unavailable")
    with pytest.raises(ValueError, match="Symbolic-link"):
        service(workspace).estimate_file_tokens("link.txt")


def test_multiple_roots_require_absolute_paths(workspace, tmp_path):
    second = tmp_path / "second"
    second.mkdir()
    (second / "b.txt").write_text("one")
    api = service(workspace, second)
    with pytest.raises(ValueError, match="absolute path"):
        api.estimate_file_tokens("main.py")
    assert api.estimate_file_tokens(str(second / "b.txt"))["tokens"] == 1


def test_rejects_directory_as_file_and_file_as_project(workspace):
    api = service(workspace)
    with pytest.raises(ValueError, match="requires a file"):
        api.estimate_file_tokens(".")
    with pytest.raises(ValueError, match="requires a folder"):
        api.estimate_project_tokens("main.py")


@pytest.mark.parametrize("top_files", [0, -1, 101])
def test_rejects_invalid_top_file_limit(workspace, top_files):
    with pytest.raises(ValueError, match="top_files"):
        service(workspace).estimate_project_tokens(".", top_files=top_files)


def test_compare_profiles(workspace):
    result = service(workspace).compare_tokenizers(
        ".", ["o200k_base", "cl100k_base"]
    )
    assert [item["label"] for item in result["profiles"]] == [
        "o200k_base", "cl100k_base"
    ]
    assert result["file_count"] == 2
    assert "root" not in result


@pytest.mark.parametrize("encodings", [[], ["o200k_base"], ["o200k_base"] * 4,
                                        ["o200k_base", "bad"], ["o200k_base"] * 2])
def test_rejects_invalid_comparison_profiles(workspace, encodings):
    with pytest.raises(ValueError):
        service(workspace).compare_tokenizers(".", encodings)


def test_compare_limits_returned_file_list(workspace):
    result = service(workspace).compare_tokenizers(
        ".", ["o200k_base", "cl100k_base"], top_files=1
    )
    assert result["file_count"] == 2
    assert result["returned_files"] == 1
    assert result["truncated"] is True


def test_rejects_excluded_file(workspace):
    with pytest.raises(ValueError, match="excluded"):
        service(workspace).estimate_file_tokens(".env")


def test_requires_existing_directory(tmp_path):
    with pytest.raises((OSError, ValueError)):
        TokenScopeMCPService([tmp_path / "missing"])


def test_requires_at_least_one_root():
    with pytest.raises(ValueError, match="At least one"):
        TokenScopeMCPService([])
