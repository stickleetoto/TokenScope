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
