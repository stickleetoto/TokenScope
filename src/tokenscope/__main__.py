"""Command-line entry point."""

from __future__ import annotations

import sys


def main() -> int:
    try:
        from .ui import run_app
    except ImportError as exc:
        print(
            "TokenScope desktop dependencies are missing. "
            "Install them with: python -m pip install -e .",
            file=sys.stderr,
        )
        print(f"Details: {exc}", file=sys.stderr)
        return 1
    return run_app()


if __name__ == "__main__":
    raise SystemExit(main())
