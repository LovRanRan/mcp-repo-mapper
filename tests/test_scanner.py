from pathlib import Path

from mcp_repo_mapper.models import DependencyEdge, DependencyGraph
from mcp_repo_mapper.scanner import (
    detect_language,
    find_cycles,
    module_name_from_path,
    scan_local_repo,
)


def test_detect_language_for_known_suffix() -> None:
    assert detect_language(Path("app.py")) == "Python"
    assert detect_language(Path("README.md")) == "Markdown"


def test_scan_local_repo_returns_files_and_language_breakdown(tmp_path: Path) -> None:
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "main.py").write_text("print('hello')\n")
    (tmp_path / "README.md").write_text("# Demo\n")

    result = scan_local_repo(str(tmp_path))

    paths = {entry.path for entry in result.files}
    assert "app" in paths
    assert "app/main.py" in paths
    assert "README.md" in paths

    languages = {item.language: item.files for item in result.languages}
    assert languages["Python"] == 1
    assert languages["Markdown"] == 1


def test_scan_local_repo_skips_default_ignored_directories(tmp_path: Path) -> None:
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "ignored.py").write_text("print('ignore')\n")
    (tmp_path / "app.py").write_text("print('keep')\n")

    result = scan_local_repo(str(tmp_path))

    paths = {entry.path for entry in result.files}
    assert "app.py" in paths
    assert ".venv" not in paths
    assert ".venv/ignored.py" not in paths


def test_scan_local_repo_respects_gitignore(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("dist/\n*.log\n")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "bundle.js").write_text("console.log('ignore')\n")
    (tmp_path / "debug.log").write_text("ignore\n")
    (tmp_path / "app.py").write_text("print('keep')\n")

    result = scan_local_repo(str(tmp_path))

    paths = {entry.path for entry in result.files}
    assert "app.py" in paths
    assert "dist" not in paths
    assert "dist/bundle.js" not in paths
    assert "debug.log" not in paths


def test_scan_local_repo_detects_python_and_fastapi_entry_points(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "from fastapi import FastAPI\n\napp = FastAPI()\n"
    )

    result = scan_local_repo(str(tmp_path))

    entry_points = {(entry.path, entry.kind) for entry in result.entry_points}
    assert ("app.py", "python_main") in entry_points
    assert ("app.py", "fastapi") in entry_points


def test_scan_local_repo_detects_node_and_docker_entry_points(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "index.ts").write_text("console.log('hello')\n")
    (tmp_path / "package.json").write_text(
        '{"scripts": {"start": "node src/index.js"}}\n'
    )
    (tmp_path / "Dockerfile").write_text("CMD python app.py\n")

    result = scan_local_repo(str(tmp_path))

    entry_points = {(entry.path, entry.kind) for entry in result.entry_points}
    assert ("package.json", "package_script") in entry_points
    assert ("src/index.ts", "node_index") in entry_points
    assert ("Dockerfile", "docker_cmd") in entry_points


def test_scan_local_repo_survives_invalid_package_json(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text("{not valid json\n")
    (tmp_path / "app.py").write_text("print('keep scanning')\n")

    result = scan_local_repo(str(tmp_path))

    paths = {entry.path for entry in result.files}
    assert "package.json" in paths
    assert "app.py" in paths

    entry_points = {(entry.path, entry.kind) for entry in result.entry_points}
    assert ("app.py", "python_main") in entry_points
    assert ("package.json", "package_script") not in entry_points


def test_scan_local_repo_handles_mixed_python_node_repo(tmp_path: Path) -> None:
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "server.py").write_text(
        "from fastapi import FastAPI\n\napp = FastAPI()\n"
    )

    (tmp_path / "frontend").mkdir()
    (tmp_path / "frontend" / "index.ts").write_text("console.log('hello')\n")

    (tmp_path / "package.json").write_text(
        '{"scripts": {"start": "vite --host 0.0.0.0"}}\n'
    )
    (tmp_path / "Dockerfile").write_text("CMD python backend/server.py\n")
    (tmp_path / "README.md").write_text("# Mixed repo\n")

    result = scan_local_repo(str(tmp_path))

    languages = {item.language: item.files for item in result.languages}
    assert languages["Python"] == 1
    assert languages["TypeScript"] == 1
    assert languages["JSON"] == 1
    assert languages["Markdown"] == 1

    entry_points = {(entry.path, entry.kind) for entry in result.entry_points}
    assert ("backend/server.py", "python_main") in entry_points
    assert ("backend/server.py", "fastapi") in entry_points
    assert ("package.json", "package_script") in entry_points
    assert ("Dockerfile", "docker_cmd") in entry_points


def test_module_name_from_path_for_regular_module() -> None:
    assert (
        module_name_from_path(Path("app/services/user_service.py"))
        == "app.services.user_service"
    )


def test_module_name_from_path_for_package_init() -> None:
    assert module_name_from_path(Path("app/__init__.py")) == "app"


def test_scan_local_repo_builds_python_dependency_graph(tmp_path: Path) -> None:
    (tmp_path / "app" / "services").mkdir(parents=True)
    (tmp_path / "app" / "main.py").write_text(
        "from app.services import user_service\n"
    )
    (tmp_path / "app" / "services" / "user_service.py").write_text(
        "def create_user() -> None:\n"
        "    return None\n"
    )

    result = scan_local_repo(str(tmp_path))

    edges = {
        (edge.source, edge.target, edge.import_type)
        for edge in result.dependency_graph.edges
    }
    assert ("app.main", "app.services.user_service", "from_import") in edges


def test_scan_local_repo_dependency_graph_ignores_external_imports(tmp_path: Path) -> None:
    (tmp_path / "app" / "services").mkdir(parents=True)
    (tmp_path / "app" / "main.py").write_text(
        "import fastapi\n"
        "import app.services.user_service\n"
    )
    (tmp_path / "app" / "services" / "user_service.py").write_text(
        "def create_user() -> None:\n"
        "    return None\n"
    )

    result = scan_local_repo(str(tmp_path))

    edges = {
        (edge.source, edge.target, edge.import_type)
        for edge in result.dependency_graph.edges
    }
    assert ("app.main", "app.services.user_service", "import") in edges
    assert all(edge.target != "fastapi" for edge in result.dependency_graph.edges)


def test_scan_local_repo_dependency_graph_resolves_relative_imports(tmp_path: Path) -> None:
    (tmp_path / "app" / "services").mkdir(parents=True)
    (tmp_path / "app" / "__init__.py").write_text("")
    (tmp_path / "app" / "main.py").write_text(
        "from .services import user_service\n"
    )
    (tmp_path / "app" / "services" / "__init__.py").write_text("")
    (tmp_path / "app" / "services" / "user_service.py").write_text(
        "def create_user() -> None:\n"
        "    return None\n"
    )

    result = scan_local_repo(str(tmp_path))

    edges = {
        (edge.source, edge.target, edge.import_type)
        for edge in result.dependency_graph.edges
    }
    assert ("app.main", "app.services.user_service", "from_import") in edges


def test_find_cycles_detects_two_node_cycle() -> None:
    graph = DependencyGraph(
        nodes=["app.a", "app.b"],
        edges=[
            DependencyEdge(source="app.a", target="app.b", import_type="import"),
            DependencyEdge(source="app.b", target="app.a", import_type="import"),
        ],
    )

    cycles = find_cycles(graph)

    assert [cycle.cycle for cycle in cycles] == [["app.a", "app.b", "app.a"]]


def test_find_cycles_deduplicates_three_node_cycle() -> None:
    graph = DependencyGraph(
        nodes=["app.a", "app.b", "app.c"],
        edges=[
            DependencyEdge(source="app.a", target="app.b", import_type="import"),
            DependencyEdge(source="app.b", target="app.c", import_type="import"),
            DependencyEdge(source="app.c", target="app.a", import_type="import"),
        ],
    )

    cycles = find_cycles(graph)

    assert len(cycles) == 1
    assert set(cycles[0].cycle[:-1]) == {"app.a", "app.b", "app.c"}
    assert cycles[0].cycle[0] == cycles[0].cycle[-1]


def test_scan_local_repo_detects_fastapi_framework(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "from fastapi import FastAPI\n\napp = FastAPI()\n"
    )

    result = scan_local_repo(str(tmp_path))

    frameworks = {framework.name for framework in result.frameworks}
    assert "FastAPI" in frameworks


def test_scan_local_repo_detects_flask_framework(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "from flask import Flask\n\napp = Flask(__name__)\n"
    )

    result = scan_local_repo(str(tmp_path))

    frameworks = {framework.name for framework in result.frameworks}
    assert "Flask" in frameworks


def test_scan_local_repo_detects_django_framework(tmp_path: Path) -> None:
    (tmp_path / "manage.py").write_text(
        "import os\n"
        "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'demo.settings')\n"
    )

    result = scan_local_repo(str(tmp_path))

    frameworks = {framework.name for framework in result.frameworks}
    assert "Django" in frameworks


def test_scan_local_repo_detects_express_framework(tmp_path: Path) -> None:
    (tmp_path / "server.js").write_text(
        "const express = require('express')\n"
        "const app = express()\n"
    )

    result = scan_local_repo(str(tmp_path))

    frameworks = {framework.name for framework in result.frameworks}
    assert "Express" in frameworks


def test_scan_local_repo_detects_spring_framework(tmp_path: Path) -> None:
    (tmp_path / "Application.java").write_text(
        "@SpringBootApplication\n"
        "public class Application {}\n"
    )

    result = scan_local_repo(str(tmp_path))

    frameworks = {framework.name for framework in result.frameworks}
    assert "Spring" in frameworks