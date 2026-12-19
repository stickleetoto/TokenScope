"""Line selection and advisory budget decisions for MCP requests."""

from __future__ import annotations

from io import StringIO
from typing import Any

from .budget import budget_usage


def validate_ranges(
    paths: list[str], ranges: dict[str, list[int]] | None
) -> dict[str, tuple[int, int]]:
    if ranges is None:
        return {}
    if not isinstance(ranges, dict):
        raise TypeError("ranges must map requested paths to [start, end]")
    checked = {}
    for path, bounds in ranges.items():
        if path not in paths:
            raise ValueError("Each ranges key must match a requested path exactly")
        if (
            not isinstance(bounds, list)
            or len(bounds) != 2
            or any(type(value) is not int for value in bounds)
            or not 1 <= bounds[0] <= bounds[1]
        ):
            raise ValueError("Expected [start, end] with integer lines 1 <= start <= end")
        checked[path] = (bounds[0], bounds[1])
    return checked


def select_lines(text: str, start: int, end: int) -> tuple[str, int]:
    """Preserve CR, LF and CRLF. Count neither a trailing phantom line nor Unicode separators."""
    number = offset = first = 0
    with StringIO(text, newline="") as stream:
        for number, _ in enumerate(stream, 1):
            if number == start:
                first = offset
            if number == end:
                return text[first:stream.tell()], number
            offset = stream.tell()
        if number < start:
            raise ValueError("Range starts beyond the last line")
        return text[first:], number


def assess_budget(
    total: int, budget: int | None, complete: bool
) -> tuple[str, dict[str, Any] | None]:
    if budget is None:
        return ("estimated" if complete else "incomplete"), None
    decision = "within_budget" if complete else "incomplete"
    if total > budget:
        decision = "over_budget"
    return decision, {
        "limit": budget,
        "remaining": max(0, budget - total) if complete else None,
        "excess": max(0, total - budget) if complete or total > budget else None,
        "usage_percent": budget_usage(total, budget) if complete else None,
    }


def read_plan(files: list[dict[str, Any]], budget: int) -> dict[str, Any]:
    """Greedily select whole requests in priority order, allowing later items to fit."""
    remaining = budget
    read, defer = [], []
    for index, item in enumerate(files):
        if not item["counted"]:
            continue
        if item["tokens"] <= remaining:
            read.append(index)
            remaining -= item["tokens"]
        else:
            defer.append(index)
    return {"read": read, "defer": defer, "tokens": budget - remaining, "remaining": remaining}
