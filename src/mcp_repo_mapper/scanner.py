import ast
import json
from pathlib import Path

from pathspec import GitIgnoreSpec

from mcp_repo_mapper.models import (
    CircularDependency,
    DependencyEdge,
    DependencyGraph,
    DetectedFramework,
    EntryPointCandidate,
    FileEntry,
    LanguageBreakdown,
    RepoScanResult,
)
from mcp_repo_mapper.paths import normalize_repo_path


class FrameworkDetector:
    def __init__(self, name: str, markers: list[str], confidence: float) -> None:
        self.name = name
        self.markers = markers
        self.confidence = confidence

    def detect(self, root: Path, files: list[FileEntry]) -> DetectedFramework | None:
        evidence: list[str] = []

        for entry in files:
            if entry.kind != "file":
                continue

            path = root / entry.path
            text = path.read_text(errors="ignore")
            if any(marker in text for marker in self.markers):
                evidence.append(entry.path)

        if not evidence:
            return None

        return DetectedFramework(
            name=self.name,
            evidence=evidence,
            confidence=self.confidence,
        )


LANGUAGE_BY_SUFFIX = {
    ".py": "Python",
    ".md": "Markdown",
    ".toml": "TOML",
    ".json": "JSON",
    ".js": "JavaScript",
    ".ts": "TypeScript",
}


DEFAULT_IGNORED_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
}


FRAMEWORK_DETECTORS = [
    FrameworkDetector(name="FastAPI", markers=["FastAPI("], confidence=0.9),
    FrameworkDetector(name="Flask", markers=["Flask("], confidence=0.85),
    FrameworkDetector(name="Django", markers=["django", "DJANGO_SETTINGS_MODULE"], confidence=0.8),
    FrameworkDetector(name="Express", markers=["express()"], confidence=0.85),
    FrameworkDetector(name="Spring", markers=["@SpringBootApplication"], confidence=0.85),
]


def detect_frameworks(root: Path, files: list[FileEntry]) -> list[DetectedFramework]:
    frameworks: list[DetectedFramework] = []

    for detector in FRAMEWORK_DETECTORS:
        detected = detector.detect(root, files)
        if detected is not None:
            frameworks.append(detected)

    return frameworks


def load_gitignore(root: Path) -> GitIgnoreSpec:
    gitignore_path = root / ".gitignore"
    if not gitignore_path.exists():
        return GitIgnoreSpec.from_lines([])

    return GitIgnoreSpec.from_lines(gitignore_path.read_text().splitlines())


def is_gitignored(path: Path, spec: GitIgnoreSpec, *, is_dir: bool) -> bool:
    path_text = path.as_posix()
    if is_dir:
        path_text = f"{path_text}/"

    return spec.match_file(path_text)


def is_ignored_path(path: Path) -> bool:
    return any(part in DEFAULT_IGNORED_DIRS for part in path.parts)


def detect_language(path: Path) -> str | None:
    return LANGUAGE_BY_SUFFIX.get(path.suffix.lower())


def load_package_json(path: Path) -> dict[str, object] | None:
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError:
        return None

    if not isinstance(data, dict):
        return None

    return data


def detect_entry_points(root: Path, files: list[FileEntry]) -> list[EntryPointCandidate]:
    candidates: list[EntryPointCandidate] = []
    file_paths = {entry.path for entry in files if entry.kind == "file"}

    for relative_path in sorted(file_paths):
        path = root / relative_path
        name = path.name

        if name in {"main.py", "app.py", "server.py"}:
            candidates.append(
                EntryPointCandidate(
                    path=relative_path,
                    kind="python_main",
                    confidence=0.75,
                )
            )

        if path.suffix == ".py":
            text = path.read_text(errors="ignore")
            if "FastAPI(" in text:
                candidates.append(
                    EntryPointCandidate(
                        path=relative_path,
                        kind="fastapi",
                        confidence=0.9,
                    )
                )

        if name == "Dockerfile":
            candidates.append(
                EntryPointCandidate(
                    path=relative_path,
                    kind="docker_cmd",
                    confidence=0.65,
                )
            )

        if name == "package.json":
            package_data = load_package_json(path)
            if package_data is not None:
                scripts = package_data.get("scripts", {})
                if isinstance(scripts, dict) and "start" in scripts:
                    candidates.append(
                        EntryPointCandidate(
                            path=relative_path,
                            kind="package_script",
                            confidence=0.85,
                        )
                    )

        if relative_path in {"index.js", "src/index.js", "index.ts", "src/index.ts"}:
            candidates.append(
                EntryPointCandidate(
                    path=relative_path,
                    kind="node_index",
                    confidence=0.7,
                )
            )
    return candidates


def module_name_from_path(path: Path) -> str:
    without_suffix = path.with_suffix("")
    parts = list(without_suffix.parts)

    if parts[-1] == "__init__":
        parts = parts[:-1]

    return ".".join(parts)


def resolve_import_target(import_name: str, known_modules: set[str]) -> str | None:
    if import_name in known_modules:
        return import_name

    return None


def resolve_relative_module_name(
    source_module: str,
    module_name: str | None,
    level: int,
) -> str | None:
    if level == 0:
        return module_name

    source_parts = source_module.split(".")
    package_parts = source_parts[:-level]

    if not package_parts:
        return None

    if module_name is None:
        return ".".join(package_parts)

    return ".".join([*package_parts, module_name])


def resolve_from_import_targets(
    module_name: str,
    imported_names: list[str],
    known_modules: set[str],
) -> list[str]:
    targets: list[str] = []

    if module_name in known_modules:
        targets.append(module_name)

    for imported_name in imported_names:
        candidate = f"{module_name}.{imported_name}"
        if candidate in known_modules:
            targets.append(candidate)

    return sorted(set(targets))


def build_python_dependency_graph(root: Path, files: list[FileEntry]) -> DependencyGraph:
    python_files = [
        entry
        for entry in files
        if entry.kind == "file" and entry.path.endswith(".py")
    ]

    module_by_path = {
        entry.path: module_name_from_path(Path(entry.path))
        for entry in python_files
    }
    known_modules = set(module_by_path.values())

    edges: list[DependencyEdge] = []

    for entry in python_files:
        source_module = module_by_path[entry.path]
        file_path = root / entry.path

        try:
            tree = ast.parse(file_path.read_text(), filename=entry.path)
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                # import app.services.user_service
                for alias in node.names:
                    target = resolve_import_target(alias.name, known_modules)
                    if target is not None:
                        edges.append(
                            DependencyEdge(
                                source=source_module,
                                target=target,
                                import_type="import",
                            )
                        )

            if isinstance(node, ast.ImportFrom):
                # from app.services import user_service
                # from app.services.user_service import create_user
                resolved_module = resolve_relative_module_name(
                    source_module=source_module,
                    module_name=node.module,
                    level=node.level,
                )

                if resolved_module is None:
                    continue

                targets = resolve_from_import_targets(
                    resolved_module,
                    [alias.name for alias in node.names],
                    known_modules,
                )

                for target in targets:
                    edges.append(
                        DependencyEdge(
                            source=source_module,
                            target=target,
                            import_type="from_import",
                        )
                    )

    return DependencyGraph(
        nodes=sorted(known_modules),
        edges=edges,
    )


def scan_local_repo(path: str) -> RepoScanResult:
    root = normalize_repo_path(path)
    files: list[FileEntry] = []
    language_counts: dict[str, tuple[int, int]] = {}
    gitignore = load_gitignore(root)

    for item in sorted(root.rglob("*")):
        relative = item.relative_to(root)
        is_dir = item.is_dir()
        if is_ignored_path(relative) or is_gitignored(relative, gitignore, is_dir=is_dir):
            continue

        relative_path = relative.as_posix()

        if is_dir:
            files.append(FileEntry(path=relative_path, kind="directory"))
            continue

        if item.is_file():
            files.append(FileEntry(path=relative_path, kind="file"))
            language = detect_language(item)
            if language is not None:
                current_files, current_bytes = language_counts.get(language, (0, 0))
                language_counts[language] = (current_files + 1, current_bytes + item.stat().st_size)

    languages = [
        LanguageBreakdown(language=language, files=file_count, bytes=byte_count)
        for language, (file_count, byte_count) in sorted(language_counts.items())
    ]

    return RepoScanResult(
        root=str(root),
        files=files,
        languages=languages,
        entry_points=detect_entry_points(root, files),
        dependency_graph=build_python_dependency_graph(root, files),
        frameworks=detect_frameworks(root, files),
    )


def normalize_cycle(cycle: list[str]) -> tuple[str, ...]:
    without_closing_node = cycle[:-1]
    rotations = [
        tuple(without_closing_node[index:] + without_closing_node[:index])
        for index in range(len(without_closing_node))
    ]
    return min(rotations)


def find_cycles(graph: DependencyGraph) -> list[CircularDependency]:
    adjacency: dict[str, list[str]] = {node: [] for node in graph.nodes}

    for edge in graph.edges:
        adjacency.setdefault(edge.source, []).append(edge.target)

    cycles: list[CircularDependency] = []
    seen_cycles: set[tuple[str, ...]] = set()

    def visit(node: str, path: list[str]) -> None:
        if node in path:
            start_index = path.index(node)
            cycle = [*path[start_index:], node]
            cycle_key = normalize_cycle(cycle)

            if cycle_key not in seen_cycles:
                seen_cycles.add(cycle_key)
                cycles.append(CircularDependency(cycle=cycle))
            return

        for neighbor in adjacency.get(node, []):
            visit(neighbor, [*path, node])

    for node in sorted(adjacency):
        visit(node, [])

    return cycles