from hashlib import sha256
from pathlib import Path

from fastmcp import FastMCP

from mcp_repo_mapper.models import (
    CircularDependency,
    DetectedFramework,
    EntryPointCandidate,
    LanguageBreakdown,
    RepoScanResult,
)
from mcp_repo_mapper.scanner import find_cycles, scan_local_repo

SCAN_CACHE: dict[str, RepoScanResult] = {}
mcp = FastMCP("mcp-repo-mapper")


def repo_hash_for_path(path: str) -> str:
    root = Path(path).resolve()
    return sha256(str(root).encode("utf-8")).hexdigest()[:16]


def scan_and_cache_repo(path: str) -> RepoScanResult:
    result = scan_local_repo(path)
    SCAN_CACHE[repo_hash_for_path(path)] = result
    return result


@mcp.resource("repo-structure://{url_hash}", mime_type="application/json")
def repo_structure(url_hash: str) -> str:
    result = SCAN_CACHE[url_hash]
    return result.model_dump_json()


@mcp.tool
def health() -> str:
    return "ok"


@mcp.tool
def scan_repo(path: str) -> RepoScanResult:
    return scan_and_cache_repo(path)


@mcp.tool
def find_circular_deps(path: str) -> list[CircularDependency]:
    result = scan_and_cache_repo(path)
    return find_cycles(result.dependency_graph)


@mcp.tool
def language_breakdown(path: str) -> list[LanguageBreakdown]:
    result = scan_and_cache_repo(path)
    return result.languages


@mcp.tool
def detect_framework(path: str) -> list[DetectedFramework]:
    result = scan_and_cache_repo(path)
    return result.frameworks


@mcp.tool
def find_entry_points(path: str) -> list[EntryPointCandidate]:
    result = scan_and_cache_repo(path)
    return result.entry_points


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
