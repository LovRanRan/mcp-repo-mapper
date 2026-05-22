import asyncio
from pathlib import Path

from fastmcp import Client

from mcp_repo_mapper.server import health, mcp, scan_repo


def test_health_returns_ok() -> None:
    assert health() == "ok"


def test_scan_repo_tool_returns_scan_result(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("print('hello')\n")

    result = scan_repo(str(tmp_path))

    assert result.root == str(tmp_path.resolve())
    assert any(entry.path == "app.py" for entry in result.files)
    assert result.languages[0].language == "Python"


def test_mcp_client_can_call_health_and_scan_repo(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("print('hello')\n")

    async def run_client() -> None:
        async with Client(mcp) as client:
            tools = await client.list_tools()
            tool_names = {tool.name for tool in tools}

            assert "health" in tool_names
            assert "scan_repo" in tool_names

            health_result = await client.call_tool("health", {})
            assert health_result.data == "ok"

            scan_result = await client.call_tool("scan_repo", {"path": str(tmp_path)})
            assert scan_result.structured_content is not None
            assert scan_result.structured_content["root"] == str(tmp_path.resolve())

    asyncio.run(run_client())