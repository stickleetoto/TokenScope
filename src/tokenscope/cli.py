"""Headless commands for inspecting file and folder token budgets."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .exporter import summary_payload
from .scanner import ProjectScanner
from .tokenizers import (
    OPENAI_ENCODINGS,
    TokenizerUnavailable,
    create_huggingface_counter,
    create_tiktoken_counter,
)


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a positive integer") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local file token inspection.")
    parser.add_argument("--version", action="version", version=f"TokenScope {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("scan", help="Count tokens in a file or folder")
    scan.add_argument("path", type=Path, help="A local file or folder")
    tokenizer = scan.add_mutually_exclusive_group()
    tokenizer.add_argument("--encoding", choices=tuple(OPENAI_ENCODINGS.values()),
                           default="o200k_base")
    tokenizer.add_argument("--tokenizer-json", type=Path, help="Local Hugging Face tokenizer")
    scan.add_argument("--json", action="store_true", help="Write JSON report to stdout")
    scan.add_argument("--budget", type=positive_int, help="Context token budget")
    scan.add_argument("--fail-over-budget", action="store_true",
                      help="Exit 3 if the count exceeds --budget")
    scan.add_argument("--no-cache", action="store_true", help="Bypass the local SQLite cache")
    return parser


def run_cli(argv: list[str]) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.fail_over_budget and args.budget is None:
        parser.error("--fail-over-budget requires --budget")
    try:
        if args.tokenizer_json is not None:
            counter = create_huggingface_counter(args.tokenizer_json)
            label = f"Local tokenizer: {args.tokenizer_json.name}"
        else:
            counter = create_tiktoken_counter(args.encoding)
            label = args.encoding
        scanner = ProjectScanner(counter, use_cache=not args.no_cache)
        path = args.path.expanduser()
        single_file = not path.is_dir()
        summary = scanner.scan_file(path) if single_file else scanner.scan(path)
    except (TokenizerUnavailable, OSError, ValueError, RuntimeError) as exc:
        print(f"TokenScope: {exc}", file=sys.stderr)
        return 1

    payload = summary_payload(summary, label)
    over_budget = False
    if args.budget is not None:
        remaining = args.budget - summary.total_tokens
        over_budget = remaining < 0
        payload["budget"] = {
            "limit": args.budget,
            "remaining": max(0, remaining),
            "excess": max(0, -remaining),
            "usage_percent": summary.total_tokens / args.budget * 100,
        }
    if args.json:
        print(json.dumps(payload, ensure_ascii=True, indent=2))
    else:
        print(f"Tokenizer: {label}")
        print("Tokens\tFile")
        for item in summary.files:
            print(f"{item.token_count:,}\t{item.path}")
        print(f"Total: {summary.total_tokens:,} tokens in {summary.file_count:,} files")
        print(f"Skipped: {summary.skipped_files:,} (excludes prefiltered paths)")
        if args.budget is not None:
            budget = payload["budget"]
            print(f"Budget: {budget['usage_percent']:.1f}% used; "
                  f"{budget['remaining']:,} remaining; {budget['excess']:,} excess")
        print(f"Cache: {summary.cache_hits:,} reused; "
              f"{summary.file_count - summary.cache_hits:,} computed")
        if summary.cache_error:
            print(summary.cache_error, file=sys.stderr)
        for warning in summary.warnings:
            print(f"Warning: {warning}", file=sys.stderr)
    if (single_file and not summary.files) or summary.warnings:
        return 1
    return 3 if args.fail_over_budget and over_budget else 0
