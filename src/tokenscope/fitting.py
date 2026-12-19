"""Choose a verified, whole-line prefix without returning source text."""

import re
from array import array
from typing import Any

from .tokenizers import TokenCounter


def fit_lines(
    text: str, budget: int, counter: TokenCounter, *, first_line: int = 1
) -> tuple[int, dict[str, Any]]:
    """Return the selected text's full cost and a measured prefix within budget.

    Line offsets are relative to the already selected text. The caller supplies
    its first line number in the original file. Prefix costs need not be monotone,
    so report only observed fits and make no global optimality claim.
    """
    if type(budget) is not int or budget < 1:
        raise ValueError("Budget must be a positive integer")
    if type(first_line) is not int or first_line < 1:
        raise ValueError("First line must be a positive integer")

    def measure(chunk: str) -> int:
        cost = counter(chunk)
        if type(cost) is not int or cost < 0:
            raise ValueError("Token count must be a nonnegative integer")
        return cost

    total = measure(text)
    result: dict[str, Any] = {
        "status": "empty", "lines": None, "tokens": 0,
        "remaining": budget, "next_line": None,
    }
    if not text:
        return total, result

    # Scanner input is bounded at 2 MiB. Store offsets instead of one string
    # per line, including for files made almost entirely of line breaks.
    ends = array("I", (m.end() for m in re.finditer(r"\r\n?|\n", text)))
    if not ends or ends[-1] < len(text):
        ends.append(len(text))

    if total <= budget:
        result.update(status="full", lines=[first_line, first_line + len(ends) - 1],
                      tokens=total, remaining=budget - total)
        return total, result

    best = total if len(ends) == 1 else measure(text[:ends[0]])
    if best > budget:
        result.update(status="no_fit", first_line_tokens=best)
        return total, result

    # low is a measured fit, high is a measured overrun. Count each entire
    # candidate in one pass so merges across line boundaries are included.
    low, high = 1, len(ends)
    while high - low > 1:
        mid = (low + high) // 2
        cost = measure(text[:ends[mid - 1]])
        if cost <= budget:
            low, best = mid, cost
        else:
            high = mid
    result.update(status="partial", lines=[first_line, first_line + low - 1],
                  tokens=best, remaining=budget - best, next_line=first_line + low)
    return total, result
