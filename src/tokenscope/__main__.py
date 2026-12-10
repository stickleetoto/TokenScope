"""Command-line entry point."""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args:
        from .cli import run_cli
        return run_cli(args)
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
