import asyncio
from pathlib import Path

from fastmcp import Client
from mcp.types import TextResourceContents

from mcp_repo_mapper.server import (
    detect_framework,
    find_circular_deps,
    find_entry_points,
    health,
    language_breakdown,
    main,
    mcp,
    repo_hash_for_path,
    scan_repo,
)


def test_health_returns_ok() -> None:
    assert health() == "ok"


def test_main_runs_stdio_transport(monkeypatch) -> None:
    calls: list[dict[str, object]] = []

    def fake_run(**kwargs: object) -> None:
        calls.append(kwargs)

    monkeypatch.setattr(mcp, "run", fake_run)

    main()

    assert calls == [{"transport": "stdio"}]


def test_scan_repo_tool_returns_scan_result(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("print('hello')\n")

    result = scan_repo(str(tmp_path))

    assert result.root == str(tmp_path.resolve())
    assert any(entry.path == "app.py" for entry in result.files)
    assert result.languages[0].language == "Python"


def test_mcp_client_can_call_health_and_scan_repo(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("print('hello')\n")
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "a.py").write_text("import app.b\n")
    (tmp_path / "app" / "b.py").write_text("import app.a\n")
    (tmp_path / "api.py").write_text(
        "from fastapi import FastAPI\n\napp = FastAPI()\n"
    )

    async def run_client() -> None:
        async with Client(mcp) as client:
            tools = await client.list_tools()
            tool_names = {tool.name for tool in tools}

            assert "health" in tool_names
            assert "scan_repo" in tool_names
            assert "find_circular_deps" in tool_names
            assert "language_breakdown" in tool_names
            assert "detect_framework" in tool_names
            assert "find_entry_points" in tool_names

            health_result = await client.call_tool("health", {})
            assert health_result.data == "ok"

            scan_result = await client.call_tool("scan_repo", {"path": str(tmp_path)})
            repo_hash = repo_hash_for_path(str(tmp_path))
            resource_contents = await client.read_resource(f"repo-structure://{repo_hash}")

            assert resource_contents
            first_resource = resource_contents[0]
            assert isinstance(first_resource, TextResourceContents)
            assert "api.py" in first_resource.text
            circular_result = await client.call_tool(
                "find_circular_deps",
                {"path": str(tmp_path)},
            )
            assert circular_result.structured_content is not None
            assert circular_result.structured_content["result"][0]["cycle"] == [
                "app.a",
                "app.b",
                "app.a",
            ]
            language_result = await client.call_tool(
                "language_breakdown",
                {"path": str(tmp_path)},
            )
            framework_result = await client.call_tool(
                "detect_framework",
                {"path": str(tmp_path)},
            )
            assert framework_result.structured_content is not None
            frameworks = {
                item["name"]
                for item in framework_result.structured_content["result"]
            }
            entry_points_result = await client.call_tool(
                "find_entry_points",
                {"path": str(tmp_path)},
            )
            assert entry_points_result.structured_content is not None
            entry_points = {
                (item["path"], item["kind"])
                for item in entry_points_result.structured_content["result"]
            }
            assert ("api.py", "fastapi") in entry_points
            assert "FastAPI" in frameworks
            assert language_result.structured_content is not None
            assert language_result.structured_content["result"][0]["language"] == "Python"
            assert scan_result.structured_content is not None
            assert scan_result.structured_content["root"] == str(tmp_path.resolve())

    asyncio.run(run_client())


def test_find_circular_deps_tool_returns_cycles(tmp_path: Path) -> None:
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "a.py").write_text("import app.b\n")
    (tmp_path / "app" / "b.py").write_text("import app.a\n")

    cycles = find_circular_deps(str(tmp_path))

    assert [cycle.cycle for cycle in cycles] == [["app.a", "app.b", "app.a"]]


def test_language_breakdown_tool_returns_languages(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("print('hello')\n")
    (tmp_path / "README.md").write_text("# Demo\n")

    languages = language_breakdown(str(tmp_path))

    assert {item.language: item.files for item in languages} == {
        "Markdown": 1,
        "Python": 1,
    }


def test_detect_framework_tool_returns_frameworks(tmp_path: Path) -> None:
    (tmp_path / "api.py").write_text(
        "from fastapi import FastAPI\n\napp = FastAPI()\n"
    )

    frameworks = detect_framework(str(tmp_path))

    assert {framework.name for framework in frameworks} == {"FastAPI"}


def test_find_entry_points_tool_returns_candidates(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "from fastapi import FastAPI\n\napp = FastAPI()\n"
    )

    entry_points = find_entry_points(str(tmp_path))

    candidates = {(entry.path, entry.kind) for entry in entry_points}
    assert ("app.py", "python_main") in candidates
    assert ("app.py", "fastapi") in candidates


def test_repo_hash_for_path_is_stable(tmp_path: Path) -> None:
    assert repo_hash_for_path(str(tmp_path)) == repo_hash_for_path(str(tmp_path))
