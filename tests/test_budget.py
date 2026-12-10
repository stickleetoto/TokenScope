import pytest

from tokenscope.budget import budget_usage


@pytest.mark.parametrize(
    ("tokens", "budget", "expected"),
    [(0, 100, 0.0), (50, 100, 50.0), (100, 100, 100.0), (150, 100, 150.0)],
)
def test_budget_usage(tokens: int, budget: int, expected: float) -> None:
    assert budget_usage(tokens, budget) == expected


@pytest.mark.parametrize(("tokens", "budget"), [(1, 0), (1, -1), (-1, 100)])
def test_invalid_budget(tokens: int, budget: int) -> None:
    with pytest.raises(ValueError):
        budget_usage(tokens, budget)
