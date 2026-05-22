import json
from pathlib import Path

from pathspec import GitIgnoreSpec

from mcp_repo_mapper.models import (
    EntryPointCandidate,
    FileEntry,
    LanguageBreakdown,
    RepoScanResult,
)
from mcp_repo_mapper.paths import normalize_repo_path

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
    )
