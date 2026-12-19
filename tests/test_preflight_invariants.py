"""Reproducible checks for mixed line endings and priority plans."""

from io import StringIO
from random import Random

import pytest

from tokenscope.preflight import read_plan, select_lines


def test_ranges_match_physical_lines():
    rng = Random(20261219)
    for _ in range(5000):
        text = "".join(
            rng.choice(("\r", "\n", "👋", "\r\n", "한", "\u2028", "a"))
            for _ in range(rng.randrange(60))
        )
        lines = StringIO(text, newline="").readlines()
        start, end = sorted(rng.randint(1, len(lines) + 4) for _ in range(2))
        if start > len(lines):
            with pytest.raises(ValueError):
                select_lines(text, start, end)
        else:
            selection, last = select_lines(text, start, end)
            assert selection == "".join(lines[start - 1:end])
            assert last == min(len(lines), end)


def test_priority_plans_account_for_every_counted_request():
    rng = Random(20261219)
    for _ in range(5000):
        rows = [
            {"counted": rng.random() > 0.1, "tokens": rng.randrange(1000)}
            for _ in range(rng.randint(1, 100))
        ]
        budget = rng.randint(1, 10000)
        plan = read_plan(rows, budget)
        read, defer = plan["read"], plan["defer"]
        assert sorted(read + defer) == [i for i, row in enumerate(rows) if row["counted"]]
        assert read == sorted(read)
        assert defer == sorted(defer)
        assert sum(rows[i]["tokens"] for i in read) == plan["tokens"] <= budget
        assert plan["remaining"] == budget - plan["tokens"]
        # At the point of deferral the current item must already be unaffordable.
        for i in defer:
            spent = sum(rows[j]["tokens"] for j in read if j < i)
            assert spent + rows[i]["tokens"] > budget
