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


def test_lists_only_configured_roots(workspace):
    result = service(workspace).list_allowed_roots()
    assert result == {
        "ok": True,
        "roots": [str(workspace.resolve())],
        "relative_paths_allowed": True,
    }


def test_check_before_read_sums_files_and_reports_budget(workspace):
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
    assert "one two three" not in str(result)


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


def test_check_before_read_reports_invalid_and_unsafe_paths(workspace, tmp_path):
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


def test_check_before_read_rejects_symlink(workspace, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("private")
    link = workspace / "link.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation is unavailable")
    result = service(workspace).check_before_read(["link.txt"])
    assert result["skipped_files"] == 1
    assert result["total_tokens"] == 0


def test_check_before_read_rejects_directories(workspace):
    result = service(workspace).check_before_read(["."])
    assert result["counted_files"] == 0
    assert result["skipped_files"] == 1


@pytest.mark.parametrize("paths", [[], ["x"] * 101, "main.py", None])
def test_check_before_read_validates_path_list(workspace, paths):
    with pytest.raises(ValueError, match="1 and 100"):
        service(workspace).check_before_read(paths)


@pytest.mark.parametrize("budget", [0, -1, True, "100"])
def test_check_before_read_validates_budget(workspace, budget):
    with pytest.raises(ValueError, match="positive integer"):
        service(workspace).check_before_read(["main.py"], budget=budget)


def test_check_before_read_validates_encoding(workspace):
    with pytest.raises(ValueError, match="Unsupported encoding"):
        service(workspace).check_before_read(["main.py"], encoding="unknown")


def test_multiple_roots_require_absolute_paths(workspace, tmp_path):
    second = tmp_path / "second"
    second.mkdir()
    (second / "b.txt").write_text("one")
    api = service(workspace, second)
    result = api.check_before_read(["b.txt", str(second / "b.txt")])
    assert result["counted_files"] == 1
    assert result["skipped_files"] == 1
    assert result["files"][1]["tokens"] == 1


def test_requires_existing_allowed_directory(tmp_path):
    with pytest.raises((OSError, ValueError)):
        TokenScopeMCPService([tmp_path / "missing"])


def test_requires_at_least_one_root():
    with pytest.raises(ValueError, match="At least one"):
        TokenScopeMCPService([])
