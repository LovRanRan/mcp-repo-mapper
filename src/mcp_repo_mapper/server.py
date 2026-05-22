from fastmcp import FastMCP

from mcp_repo_mapper.models import RepoScanResult
from mcp_repo_mapper.scanner import scan_local_repo

mcp = FastMCP("mcp-repo-mapper")


@mcp.tool
def health() -> str:
    return "ok"


@mcp.tool
def scan_repo(path: str) -> RepoScanResult:
    return scan_local_repo(path)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()