"""Context-budget calculations independent of the UI."""


def budget_usage(total_tokens: int, budget: int) -> float:
    """Return the percentage of the budget used, including values above 100%."""
    if budget <= 0 or total_tokens < 0:
        raise ValueError("Budget must be positive and token count nonnegative")
    return total_tokens / budget * 100
