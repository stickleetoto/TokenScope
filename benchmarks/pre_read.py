"""Measure an in-memory MCP exchange on a fixed set of TokenScope source files."""

import argparse
import asyncio
import json
from pathlib import Path

from mcp import Client

from tokenscope import __version__
from tokenscope.mcp_server import create_mcp_server
from tokenscope.tokenizers import create_tiktoken_counter

ROOT = Path(__file__).resolve().parents[1]
PATHS = [
    f"src/tokenscope/{name}.py"
    for name in (
        "scanner", "tokenizers", "cache", "cli", "models",
        "budget", "filtering", "compare", "exporter", "ui",
    )
]


async def main(calls: int):
    count = create_tiktoken_counter("o200k_base")
    server = create_mcp_server([ROOT], use_cache=False)
    async with Client(server) as client:
        listed = await client.list_tools()
        catalog = count(listed.model_dump_json(by_alias=True, exclude_none=True))
        print(f"TokenScope {__version__}, o200k_base, tools/list result: {catalog} tokens")
        print("case,arguments,reply,estimated_file_text,planned_file_text,session_overhead")

        async def measure(label, args):
            result = await client.call_tool("check_before_read", args)
            payload = result.structured_content
            if result.is_error or not payload or not payload["complete"]:
                raise RuntimeError(f"Incomplete benchmark case: {label}")
            text = "".join(block.text for block in result.content)
            request = count(json.dumps(args, separators=(",", ":")))
            total = payload["total_tokens"]
            planned = payload.get("plan", {}).get("tokens", total)
            if args.get("fit"):
                planned = payload["fit"]["tokens"]
            reply = count(text)
            overhead = catalog + calls * (request + reply)
            print(f"{label},{request},{reply},{total},{planned},{overhead}")
            return total

        tool = next(item for item in listed.tools if item.name == "check_before_read")
        if "fit" in tool.input_schema["properties"]:
            await measure("fit-500", {
                "paths": PATHS[:1], "budget": 500, "compact": True, "fit": True,
            })
        for size in (1, 5, 10):
            args = {"paths": PATHS[:size], "budget": 32000}
            full = await measure(f"full-{size}", args)
            if __version__ != "1.0.0":
                compact = await measure(f"compact-{size}", {**args, "compact": True})
                if full != compact:
                    raise RuntimeError("Compact mode changed the estimated total")
        if __version__ != "1.0.0":
            await measure("slice", {
                "paths": PATHS[:1], "ranges": {PATHS[0]: [1, 40]},
                "compact": True, "budget": 32000,
            })
            await measure("priority", {
                "paths": PATHS, "compact": True, "budget": 4000, "plan": True,
            })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--calls", type=int, default=1,
        help="Model this many identical calls per catalog load for each case.",
    )
    options = parser.parse_args()
    if options.calls < 1:
        parser.error("--calls must be positive")
    asyncio.run(main(options.calls))
