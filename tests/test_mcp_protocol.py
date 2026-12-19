import asyncio

import pytest

pytest.importorskip("mcp")
from mcp import Client

from tokenscope.mcp_server import create_mcp_server


def test_server_exposes_pre_read_tools_and_answers_in_memory(tmp_path):
    (tmp_path / "sample.txt").write_text("one two three")

    def counter_factory(name):
        def count(text):
            return len(text.split())
        count.cache_key = f"test:{name}"
        return count

    server = create_mcp_server(
        [tmp_path], use_cache=False, counter_factory=counter_factory
    )

    async def exercise():
        async with Client(server) as client:
            listed = await client.list_tools()
            names = {tool.name for tool in listed.tools}
            assert names == {"list_allowed_roots", "check_before_read"}
            result = await client.call_tool(
                "check_before_read",
                {"paths": ["sample.txt"], "budget": 10},
            )
            payload = result.structured_content
            assert payload["total_tokens"] == 3
            assert payload["decision"] == "within_budget"
            assert "one two three" not in str(payload)

    asyncio.run(exercise())


def test_range_plan_and_validation_over_mcp(tmp_path):
    (tmp_path / "sample.txt").write_bytes(b"PRIVATE\nabc\nxyz")

    async def exercise():
        server = create_mcp_server([tmp_path], use_cache=False, counter_factory=lambda _: len)
        async with Client(server) as client:
            args = {
                "paths": ["sample.txt"],
                "ranges": {"sample.txt": [2, 2]},
                "budget": 4,
                "plan": True,
                "compact": True,
            }
            result = await client.call_tool("check_before_read", args)
            assert result.structured_content["plan"]["read"] == [0]
            assert result.structured_content["total_tokens"] == 4
            assert "PRIVATE" not in str(result)
            assert "abc" not in str(result)
            for invalid in (
                {"budget": True},
                {"ranges": {"sample.txt": [True, 2]}},
                {"ranges": {"sample.txt": ["1", 2]}},
                {"ranges": {"sample.txt": [2, 1]}},
            ):
                rejected = await client.call_tool("check_before_read", args | invalid)
                assert rejected.is_error

    asyncio.run(exercise())
