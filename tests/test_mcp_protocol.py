import asyncio

import pytest

pytest.importorskip("mcp")
from mcp import Client

from tokenscope.mcp_server import create_mcp_server


def test_server_exposes_tools_and_answers_in_memory(tmp_path):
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
            tools = listed[0] if isinstance(listed, tuple) else listed
            names = {tool.name for tool in tools}
            assert names == {
                "list_allowed_roots",
                "estimate_file_tokens",
                "estimate_project_tokens",
                "compare_tokenizers",
            }
            result = await client.call_tool(
                "estimate_file_tokens", {"path": "sample.txt"}
            )
            assert result.structured_content["tokens"] == 3

    asyncio.run(exercise())
