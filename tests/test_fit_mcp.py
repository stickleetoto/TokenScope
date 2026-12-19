import asyncio

import pytest

from tokenscope.mcp_server import TokenScopeMCPService, create_mcp_server


@pytest.fixture
def service(tmp_path):
    (tmp_path / "a").write_bytes("hidden\r\n🙂a\r\nsecond\nlast".encode("utf-8-sig"))
    return TokenScopeMCPService([tmp_path], counter_factory=lambda _: len)


@pytest.mark.parametrize("compact", [True, False])
def test_fit_within_requested_range(service, compact):
    result = service.check_before_read(
        ["a"], budget=4, ranges={"a": [2, 3]}, compact=compact, fit=True
    )
    assert result["complete"] and result["decision"] == "over_budget"
    assert result["total_tokens"] == result["files"][0]["tokens"] == 11
    assert result["files"][0]["lines"] == [2, 3]
    assert result["fit"]["lines"] == [2, 2]
    assert result["fit"]["tokens"] == 4
    assert result["fit"]["next_line"] == 3
    assert "hidden" not in str(result)
    assert "second" not in str(result)
    assert "🙂" not in str(result)


def test_full_file_and_recount(service):
    args = {"paths": ["a"], "budget": 13}
    payload = service.check_before_read(**args, fit=True)
    assert payload["fit"]["lines"] == [1, 2]
    check = service.check_before_read(**args, ranges={"a": payload["fit"]["lines"]})
    assert check["decision"] == "within_budget"
    assert check["total_tokens"] == payload["fit"]["tokens"]
    assert "fit" not in check


def test_reuses_one_snapshot(service, monkeypatch):
    calls = []

    def read(self, target):
        calls.append(target)
        return "1\n2\n3" if len(calls) == 1 else "changed"

    monkeypatch.setattr("tokenscope.scanner.ProjectScanner.read_text_file", read)
    result = service.check_before_read(["a"], budget=2, fit=True)
    assert len(calls) == 1
    assert result["total_tokens"] == 5 and result["fit"]["tokens"] == 2


def test_fit_requires_single_path_and_budget(service):
    for args in ({"paths": ["a"]}, {"paths": ["a", "a"], "budget": 10},
                 {"paths": ["a"], "budget": 10, "plan": True}):
        with pytest.raises(ValueError):
            service.check_before_read(**args, fit=True)


def test_failed_selection_never_suggests_a_range(service, tmp_path):
    (tmp_path / ".env").write_text("secret")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist/a").write_text("generated")
    (tmp_path / "big").write_bytes(b"z" * (2**21 + 1))
    (tmp_path / "bin").write_bytes(b"header\n\x00")
    for path in (".env", "dist/a", "missing", "big", "bin", "a"):
        result = service.check_before_read(
            [path], fit=True, budget=99, compact=True,
            ranges={path: [80, 90]} if path == "a" else None,
        )
        assert not result["complete"]
        assert result["decision"] == "incomplete" and result["fit"] is None


def test_fit_via_protocol(tmp_path):
    client_type = pytest.importorskip("mcp").Client
    (tmp_path / "f").write_bytes(b"alpha\nbeta\n")

    async def exercise():
        server = create_mcp_server([tmp_path], counter_factory=lambda _: len)
        async with client_type(server) as client:
            args = {"paths": ["f"], "budget": 6, "fit": True, "compact": True}
            response = await client.call_tool("check_before_read", args)
            assert response.structured_content["fit"]["lines"] == [1, 1]
            assert "alpha" not in str(response)
            assert "beta" not in str(response)
            for invalid in ({"fit": 1}, {"budget": True}, {"plan": True}):
                rejected = await client.call_tool("check_before_read", args | invalid)
                assert rejected.is_error

    asyncio.run(exercise())
