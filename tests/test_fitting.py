from io import StringIO
from random import Random

import pytest

from tokenscope.fitting import fit_lines


def test_exact_fit_with_physical_line_endings():
    text = "가🙂\r\n\rabc\nmore"
    total, fit = fit_lines(text, 5, len, first_line=11)
    assert total == len(text)
    assert fit == {
        "status": "partial", "lines": [11, 12], "tokens": 5,
        "remaining": 0, "next_line": 13,
    }


@pytest.mark.parametrize("text, last", [("a", 1), ("a\n", 1), ("a\r\nb", 2), ("a\u2028b", 1)])
def test_whole_selection(text, last):
    total, fit = fit_lines(text, len(text), len)
    assert fit["status"] == "full"
    assert fit["lines"] == [1, last]
    assert fit["tokens"] == total == len(text)
    assert fit["next_line"] is None


def test_empty_has_no_synthetic_range():
    assert fit_lines("", 12, len) == (
        0, {"status": "empty", "lines": None, "tokens": 0, "remaining": 12, "next_line": None}
    )


def test_do_not_cut_or_skip_oversized_first_line():
    total, fit = fit_lines("abcde\nx", 4, len)
    assert total == 7
    assert fit == {
        "status": "no_fit", "lines": None, "tokens": 0, "remaining": 4,
        "next_line": None, "first_line_tokens": 6,
    }


def test_count_joint_text_even_when_token_costs_do_not_add():
    costs = {"a\n": 3, "a\nb\n": 4, "a\nb\nc": 7}
    _, fit = fit_lines("a\nb\nc", 4, costs.__getitem__)
    assert fit["lines"] == [1, 2]
    assert fit["tokens"] == 4


def test_verified_even_for_nonmonotone_costs():
    text = "a\nb\nc\nd\ne"
    costs = {2: 2, 4: 7, 6: 3, 8: 6, 9: 8}
    _, fit = fit_lines(text, 4, lambda s: costs[len(s)])
    end = fit["lines"][1]
    assert fit["tokens"] == costs[2 * end] <= 4


def test_search_uses_logarithmic_counter_calls():
    calls = []

    def count(text):
        calls.append(len(text))
        return len(text)

    _, fit = fit_lines("x\n" * 65536, 100001, count)
    assert fit["lines"] == [1, 50000]
    assert len(calls) <= 19


@pytest.mark.parametrize("bad", [0, -1, True, 0.1])
def test_invalid_budget(bad):
    with pytest.raises(ValueError):
        fit_lines("a", bad, len)


def test_random_windows_match_exhaustive_search_for_character_counter():
    rng = Random(120)
    for _ in range(1500):
        text = "".join(rng.choices(["가", "A", "🙂", "\n", "\r", "\r\n"], k=rng.randrange(80)))
        budget = rng.randint(1, 60)
        lines = StringIO(text, newline="").readlines()
        n = max(i for i in range(len(lines) + 1) if len("".join(lines[:i])) <= budget)
        total, fit = fit_lines(text, budget, len)
        assert total == len(text)
        assert fit["lines"] == ([1, n] if n else None)
        assert fit["tokens"] == len("".join(lines[:n])) == budget - fit["remaining"]
        assert fit["next_line"] == (n + 1 if 0 < n < len(lines) else None)
