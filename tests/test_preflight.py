"""End-to-end service checks with a deterministic character counter."""
import pytest

from tokenscope.mcp_server import TokenScopeMCPService


@pytest.fixture
def api(tmp_path):
    (tmp_path / "a").write_bytes(b"abcdef")
    (tmp_path / "b").write_bytes(b"12345")
    (tmp_path / "c").write_bytes(b"ab")
    (tmp_path / "lines").write_bytes("제목\r\n가🙂\r\nend".encode("utf-8-sig"))
    return TokenScopeMCPService([tmp_path], counter_factory=lambda _: len)


@pytest.mark.parametrize("paths", [["missing"], ["a", "missing"], ["a", ".env"]])
def test_incomplete_never_claims_headroom(api, paths):
    result = api.check_before_read(paths, budget=10)
    assert result["complete"] is False
    assert result["decision"] == "incomplete"
    assert result["budget"]["remaining"] is None
    assert result["budget"]["usage_percent"] is None


def test_partial_overrun_is_a_lower_bound(api):
    result = api.check_before_read(["missing", "a"], budget=3, plan=True)
    assert result["decision"] == "over_budget"
    assert result["complete"] is False
    assert result["budget"]["excess"] == 3
    assert result["plan"] is None


def test_incomplete_without_budget(api):
    assert api.check_before_read(["missing"])["decision"] == "incomplete"


def test_line_selection_preserves_terminators_and_excludes_bom(api):
    result = api.check_before_read(["lines", "c"], ranges={"lines": [2, 2]}, budget=6)
    assert result["decision"] == "within_budget"
    assert result["total_tokens"] == 6
    row = result["files"][0]
    assert row["lines"] == [2, 2]
    assert row["characters"] == 4
    assert row["bytes"] == len("가🙂\r\n".encode())
    assert not row["cache_hit"]
    assert "가🙂" not in str(result)


def test_range_end_clips_at_last_physical_line(api):
    row = api.check_before_read(["lines"], ranges={"lines": [3, 99]})["files"][0]
    assert row["lines"] == [3, 3]
    assert row["tokens"] == 3


def test_no_phantom_line_after_newline(api, tmp_path):
    (tmp_path / "t").write_bytes(b"ab\rcd\n")
    assert api.check_before_read(["t"], ranges={"t": [2, 2]})["total_tokens"] == 3
    assert not api.check_before_read(["t"], ranges={"t": [3, 3]})["complete"]


@pytest.mark.parametrize("bad", [[0, 1], [2, 1], [True, 2], ["1", 2], [1], [1, 2, 3], None])
def test_invalid_range_never_falls_back_to_whole_file(api, bad):
    with pytest.raises(ValueError):
        api.check_before_read(["a"], ranges={"a": bad})


def test_unmatched_key(api):
    with pytest.raises(ValueError):
        api.check_before_read(["a"], ranges={"b": [1, 1]})


def test_alias_conflicts_do_not_silently_undercount(api):
    result = api.check_before_read(["lines", "./lines"], ranges={"lines": [1, 1]})
    assert not result["complete"]
    assert result["skipped_files"] == 1


def test_policy_applies_to_whole_file_and_range(api, tmp_path):
    (tmp_path / ".env").write_text("hidden")
    (tmp_path / "build").mkdir()
    (tmp_path / "build/out.py").write_text("generated")
    (tmp_path / "binary.txt").write_bytes(b"first\n\x00")
    (tmp_path / "large").write_bytes(b"x" * (2**21 + 1))
    paths = [".env", "build/out.py", "binary.txt", "large"]
    for ranges in (None, {p: [1, 1] for p in paths}):
        result = api.check_before_read(paths, ranges=ranges, compact=True)
        assert result["skipped_files"] == len(paths)
        assert result["total_tokens"] == 0
        assert "hidden" not in str(result)


def test_plan_keeps_priority_and_fills_gaps(api):
    result = api.check_before_read(["a", "b", "c", "./a"], budget=8, plan=True)
    assert result["decision"] == "over_budget"
    assert result["total_tokens"] == 13
    assert result["plan"] == {"read": [0, 2], "defer": [1], "tokens": 8, "remaining": 0}


def test_plan_requires_budget(api):
    with pytest.raises(ValueError):
        api.check_before_read(["a"], plan=True)


def test_compact_preserves_counts_and_failures(api):
    result = api.check_before_read(["a", "a", "missing"], compact=True, budget=100, plan=True)
    assert result["decision"] == "incomplete"
    assert result["total_tokens"] == 6
    assert result["plan"] is None
    assert result["files"][0] == {"path": "a", "tokens": 6}
    assert result["files"][1]["status"] == "duplicate"
    assert result["files"][2]["reason"]
    assert "scope_note" not in result


def test_cache_isolation(tmp_path, monkeypatch):
    monkeypatch.setattr("tokenscope.scanner.default_cache_path", lambda: tmp_path / "cache.db")

    def counter(text):
        return len(text)

    counter.cache_key = "test-slices"
    api = TokenScopeMCPService([tmp_path], counter_factory=lambda _: counter)
    (tmp_path / "a").write_bytes(b"first\nsecond")
    assert api.check_before_read(["a"])["total_tokens"] == 12
    assert api.check_before_read(["a"], ranges={"a": [1, 1]})["total_tokens"] == 6
    last = api.check_before_read(["a"])["files"][0]
    assert last["cache_hit"] and last["tokens"] == 12


def test_empty_and_unicode_line_separator(api, tmp_path):
    (tmp_path / "empty").write_bytes(b"")
    (tmp_path / "unicode").write_text("a\u2028b", encoding="utf-8")
    assert not api.check_before_read(["empty"], ranges={"empty": [1, 1]})["complete"]
    assert api.check_before_read(["unicode"], ranges={"unicode": [1, 1]})["total_tokens"] == 3


@pytest.mark.parametrize("compact", [False, True])
def test_same_relative_name_in_two_roots(tmp_path, compact):
    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()
    (left / "a").write_bytes(b"1")
    (right / "a").write_bytes(b"234")
    api = TokenScopeMCPService([left, right], counter_factory=lambda _: len)
    paths = [str(right / "a"), str(left / "a"), str(right / "a")]
    result = api.check_before_read(paths, compact=compact, budget=2, plan=True)
    assert [item["root_index"] for item in result["files"]] == [1, 0, 1]
    assert [item["path"] for item in result["files"]] == ["a", "a", "a"]
    assert result["plan"]["read"] == [1]
    assert result["total_tokens"] == 4
    assert str(tmp_path) not in str(result)
