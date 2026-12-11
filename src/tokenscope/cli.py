"""Headless commands for inspecting file and folder token budgets."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .claude_api import count_file_with_claude
from .claude_benchmark import benchmark_claude
from .claude_boundary_benchmark import benchmark_message_boundaries
from .compare import Profile, compare_path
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
    claude = commands.add_parser(
        "claude-count", help="Compare a file's local estimate with Anthropic's token-count API"
    )
    claude.add_argument("path", type=Path, help="One local text file")
    claude.add_argument("--model", default="claude-opus-5-5", help="Claude model ID")
    claude.add_argument("--encoding", choices=tuple(OPENAI_ENCODINGS.values()),
                        default="o200k_base", help="Local baseline encoding")
    claude.add_argument("--system", help="Optional system prompt included in Claude's count")
    claude.add_argument("--json", action="store_true", help="Write results as JSON")
    claude.add_argument("--send-to-anthropic", action="store_true",
                        help="Confirm that this file's text may be sent to Anthropic")
    benchmark = commands.add_parser(
        "claude-benchmark", help="Compare Claude token counts on built-in synthetic samples"
    )
    benchmark.add_argument("--model", action="append",
                            help="Claude model ID; repeat to compare up to three models")
    benchmark.add_argument("--encoding", choices=tuple(OPENAI_ENCODINGS.values()),
                            default="o200k_base", help="Local baseline encoding")
    benchmark.add_argument("--json", action="store_true", help="Write benchmark JSON")
    benchmark.add_argument("--send-to-anthropic", action="store_true",
                            help="Confirm built-in synthetic samples may be sent to Anthropic")
    boundary = commands.add_parser(
        "claude-boundary-benchmark",
        help="Compare Claude token counts across request and message boundaries",
    )
    boundary.add_argument("--model", action="append",
                          help="Claude model ID; repeat to compare up to three models")
    boundary.add_argument("--encoding", choices=tuple(OPENAI_ENCODINGS.values()),
                          default="o200k_base", help="Local baseline encoding")
    boundary.add_argument("--json", action="store_true", help="Write benchmark JSON")
    boundary.add_argument("--send-to-anthropic", action="store_true",
                          help="Confirm built-in synthetic samples may be sent to Anthropic")
    mcp = commands.add_parser("mcp", help="Start the TokenScope MCP server over stdio")
    mcp.add_argument("--root", action="append", type=Path, required=True,
                     help="Allowed directory; repeat to allow more roots")
    mcp.add_argument("--encoding", choices=tuple(OPENAI_ENCODINGS.values()),
                     default="o200k_base")
    mcp.add_argument("--no-cache", action="store_true", help="Disable SQLite caching")
    compare = commands.add_parser("compare", help="Compare tokenizers on the same files")
    compare.add_argument("path", type=Path, help="A local file or folder")
    compare.add_argument("--encoding", action="append", choices=tuple(OPENAI_ENCODINGS.values()),
                         help="Repeat for each OpenAI encoding")
    compare.add_argument("--tokenizer-json", action="append", type=Path,
                         help="Repeat for each local Hugging Face tokenizer.json")
    compare.add_argument("--json", action="store_true", help="Write comparison JSON")
    compare.add_argument("--no-cache", action="store_true", help="Bypass SQLite")
    return parser


def run_cli(argv: list[str]) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "compare":
        return run_compare(args)
    if args.command == "mcp":
        return run_mcp(args)
    if args.command == "claude-count":
        return run_claude_count(args)
    if args.command == "claude-benchmark":
        return run_claude_benchmark(args)
    if args.command == "claude-boundary-benchmark":
        return run_claude_boundary_benchmark(args)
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


def run_compare(args: argparse.Namespace) -> int:
    encodings = args.encoding or ([] if args.tokenizer_json else list(OPENAI_ENCODINGS.values()))
    paths = args.tokenizer_json or []
    labels = [*encodings, *(f"hf:{path.expanduser().resolve()}" for path in paths)]
    if len(labels) < 2 or len(set(labels)) != len(labels):
        print("TokenScope: specify at least two distinct tokenizers", file=sys.stderr)
        return 2
    try:
        profiles = tuple(Profile(name, create_tiktoken_counter(name)) for name in encodings)
        profiles += tuple(Profile(f"hf:{path.expanduser().resolve()}", create_huggingface_counter(path))
                          for path in paths)
        result = compare_path(args.path, profiles, use_cache=not args.no_cache)
    except (TokenizerUnavailable, OSError, ValueError, RuntimeError) as exc:
        print(f"TokenScope: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=True, indent=2))
    else:
        print(f"Compared {result['file_count']:,} files; skipped {result['skipped_files']:,}")
        print("Tokenizer\tTokens\tCache hits")
        for profile in result["profiles"]:
            print(f"{profile['label']}\t{profile['tokens']:,}\t{profile['cache_hits']:,}")
            if profile["cache_error"]:
                print(profile["cache_error"], file=sys.stderr)
        for warning in result["warnings"]:
            print(f"Warning: {warning}", file=sys.stderr)
    return 1 if result["warnings"] else 0


def run_mcp(args: argparse.Namespace) -> int:
    try:
        from .mcp_server import create_mcp_server
        server = create_mcp_server(args.root, default_encoding=args.encoding,
                                   use_cache=not args.no_cache)
    except ImportError as exc:
        print("TokenScope MCP support is optional. Install it with: "
              "python -m pip install -e \".[mcp]\"", file=sys.stderr)
        print(f"Details: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"TokenScope MCP: {exc}", file=sys.stderr)
        return 1
    # stdio is a machine protocol: do not print status messages to stdout.
    server.run(transport="stdio")
    return 0


def run_claude_count(args: argparse.Namespace) -> int:
    if not args.send_to_anthropic:
        print(
            "TokenScope: this command sends the selected file text to Anthropic. "
            "Review the file and add --send-to-anthropic to continue.",
            file=sys.stderr,
        )
        return 2
    try:
        result = count_file_with_claude(
            args.path, model=args.model, encoding=args.encoding, system=args.system
        )
    except Exception as exc:
        print(f"TokenScope Claude API test failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=True, indent=2))
    else:
        print(f"File: {result['file']}")
        print(f"Claude model: {result['model']}")
        print(f"Claude input tokens: {result['claude_input_tokens']:,}")
        print(f"Local {result['local_encoding']} raw-text estimate: "
              f"{result['local_raw_text_tokens']:,}")
        print(f"Difference: {result['difference_tokens']:+,} tokens "
              f"({result['difference_percent']:+.2f}%)"
              if result["difference_percent"] is not None else "Difference: n/a")
        print("Note: Claude's count includes message framing and the optional system prompt; "
              "the local estimate counts raw file text only.")
    return 0


def run_claude_benchmark(args: argparse.Namespace) -> int:
    if not args.send_to_anthropic:
        print(
            "TokenScope: the built-in synthetic benchmark samples will be sent to Anthropic. "
            "Add --send-to-anthropic to continue.",
            file=sys.stderr,
        )
        return 2
    try:
        result = benchmark_claude(models=args.model, encoding=args.encoding)
    except Exception as exc:
        print(f"TokenScope Claude benchmark failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=True, indent=2))
        return 0

    print(
        f"Claude synthetic benchmark: {result['sample_count']} samples, "
        f"{result['request_count']} API requests"
    )
    print("Model\tSample\tLocal\tClaude\tDifference")
    for model_result in result["models"]:
        for sample in model_result["samples"]:
            percent = (
                f"{sample['difference_percent']:+.1f}%"
                if sample["difference_percent"] is not None else "n/a"
            )
            print(
                f"{model_result['model']}\t{sample['category']}\t"
                f"{sample['local_tokens']:,}\t{sample['claude_input_tokens']:,}\t"
                f"{sample['difference_tokens']:+,} ({percent})"
            )
        percent = (
            f"{model_result['difference_percent']:+.1f}%"
            if model_result["difference_percent"] is not None else "n/a"
        )
        print(
            f"TOTAL {model_result['model']}\t—\t{model_result['local_total_tokens']:,}\t"
            f"{model_result['claude_total_input_tokens']:,}\t"
            f"{model_result['difference_tokens']:+,} ({percent})"
        )
    print("Only built-in synthetic samples were sent. No local files were read.")
    print("Claude counts include message structure; compare as workload measurements, "
          "not pure tokenizer-only counts.")
    return 0


def run_claude_boundary_benchmark(args: argparse.Namespace) -> int:
    if not args.send_to_anthropic:
        print(
            "TokenScope: built-in synthetic samples will be sent to Anthropic. "
            "Add --send-to-anthropic to continue.",
            file=sys.stderr,
        )
        return 2
    try:
        result = benchmark_message_boundaries(models=args.model, encoding=args.encoding)
    except Exception as exc:
        print(f"TokenScope Claude boundary benchmark failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=True, indent=2))
        return 0

    print(
        f"Claude message-boundary benchmark: {result['sample_count']} samples, "
        f"{result['request_count']} API requests"
    )
    for model_result in result["models"]:
        print(f"\nModel: {model_result['model']}")
        print("Strategy\tRequests\tMessages\tLocal\tClaude\tDifference")
        for name, item in model_result["strategies"].items():
            print(
                f"{name}\t{item['api_requests']}\t{item['message_count']}\t"
                f"{item['local_tokens']:,}\t{item['claude_input_tokens']:,}\t"
                f"{item['difference_tokens']:+,}"
            )
        print("Deltas (Claude input tokens):")
        for name, value in model_result["deltas"].items():
            print(f"  {name}: {value:+,}")
    print("\nOnly built-in synthetic samples were sent; no local files were read.")
    print("No model response was generated. Local counts are text-only baselines.")
    return 0
