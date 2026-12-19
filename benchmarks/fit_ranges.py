"""Replay budgeted prefixes against independent line slices and tiktoken counts."""

import json
from io import StringIO
from pathlib import Path

import tiktoken

from tokenscope.mcp_server import TokenScopeMCPService
from tokenscope.tokenizers import OPENAI_ENCODINGS, create_tiktoken_counter

ROOT = Path(__file__).resolve().parents[1]
FILES = ("scanner", "cache", "tokenizers", "models", "ui", "compare")
BUDGETS = (64, 128, 256, 500, 1000, 2000)


def replay(encoding: str) -> dict[str, int]:
    tokenizer = tiktoken.get_encoding(encoding)
    counter = create_tiktoken_counter(encoding)
    service = TokenScopeMCPService(
        [ROOT], default_encoding=encoding, use_cache=False, counter_factory=lambda _: counter
    )

    def count(text: str) -> int:
        return len(tokenizer.encode_ordinary(text))

    def check(path: str, lines: list[str], start: int, budget: int) -> int | None:
        result = service.check_before_read(
            [path], budget=budget, ranges={path: [start, len(lines)]}, compact=True, fit=True
        )
        if not result["complete"]:
            raise RuntimeError(f"Skipped {path} at {start}")
        fit = result["fit"]
        if fit["status"] == "no_fit":
            if count(lines[start - 1]) <= budget:
                raise RuntimeError(f"Unexpected refusal for {path} at {start}")
            return None
        first, last = fit["lines"]
        actual = count("".join(lines[first - 1:last]))
        expected_next = last + 1 if last < len(lines) else None
        if not (
            first == start <= last <= len(lines)
            and actual == fit["tokens"] <= budget
            and fit["remaining"] == budget - actual
            and fit["next_line"] == expected_next
        ):
            raise RuntimeError(f"Bad fit for {path} at {start} with budget {budget}")
        return last

    cases = fixed_over = no_fit = pages = 0
    for name in FILES:
        path = f"src/tokenscope/{name}.py"
        raw = (ROOT / path).read_bytes().decode("utf-8-sig")
        lines = StringIO(raw, newline="").readlines()

        for start in (1, len(lines) // 2 + 1, len(lines) - 4):
            for budget in BUDGETS:
                cases += 1
                fixed_over += count("".join(lines[start - 1:start + 39])) > budget
                no_fit += check(path, lines, start, budget) is None

        cursor = 1
        chunks = []
        while cursor <= len(lines):
            last = check(path, lines, cursor, 500)
            if last is None:
                raise RuntimeError(f"Cannot paginate {name} at {cursor} with 500 tokens")
            chunks.append("".join(lines[cursor - 1:last]))
            pages += 1
            cursor = last + 1
        if "".join(chunks) != raw:
            raise RuntimeError(f"Incomplete reconstruction of {name}")

    return {
        "cases": cases, "fixed_40_over_budget": fixed_over,
        "verified_ranges": cases - no_fit, "no_fit": no_fit, "pages_at_500": pages,
    }


if __name__ == "__main__":
    print(json.dumps({name: replay(name) for name in OPENAI_ENCODINGS.values()}, indent=2))
