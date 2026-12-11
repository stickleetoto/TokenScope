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


def test_check_before_read_sums_selected_files_and_budget(workspace):
    result = service(workspace).check_before_read(
        ["main.py", "README.md"], budget=4
    )
    assert result["ok"] is True
    assert result["complete"] is True
    assert result["decision"] == "over_budget"
    assert result["counted_files"] == 2
    assert result["total_tokens"] == 5
    assert result["budget"] == {
        "limit": 4, "remaining": 0, "excess": 1, "usage_percent": 125.0
    }
    assert [item["tokens"] for item in result["files"]] == [3, 2]
    assert all("content" not in item for item in result["files"])


def test_check_before_read_within_budget(workspace):
    result = service(workspace).check_before_read(["main.py"], budget=10)
    assert result["decision"] == "within_budget"
    assert result["budget"]["remaining"] == 7


def test_check_before_read_without_budget(workspace):
    result = service(workspace).check_before_read(["main.py"])
    assert result["decision"] == "estimated"
    assert result["budget"] is None


def test_check_before_read_deduplicates_files(workspace):
    result = service(workspace).check_before_read(["main.py", "main.py"])
    assert result["total_tokens"] == 3
    assert result["counted_files"] == 1
    assert result["files"][1]["status"] == "duplicate"


def test_check_before_read_reports_unsafe_or_invalid_paths(workspace, tmp_path):
    outside = tmp_path / "private.txt"
    outside.write_text("secret content")
    result = service(workspace).check_before_read(
        ["main.py", "../private.txt", ".env", "missing.txt"]
    )
    assert result["complete"] is False
    assert result["counted_files"] == 1
    assert result["skipped_files"] == 3
    assert result["total_tokens"] == 3
    assert all("secret content" not in str(item) for item in result["files"])


@pytest.mark.parametrize("paths", [[], ["x"] * 101, "main.py", None])
def test_check_before_read_validates_path_list(workspace, paths):
    with pytest.raises(ValueError, match="1 and 100"):
        service(workspace).check_before_read(paths)


@pytest.mark.parametrize("budget", [0, -1, True, "100"])
def test_check_before_read_validates_budget(workspace, budget):
    with pytest.raises(ValueError, match="positive integer"):
        service(workspace).check_before_read(["main.py"], budget=budget)


def test_check_before_read_rejects_directories(workspace):
    result = service(workspace).check_before_read(["."])
    assert result["counted_files"] == 0
    assert result["skipped_files"] == 1
