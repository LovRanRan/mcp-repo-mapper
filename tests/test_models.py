import pytest
from pydantic import ValidationError

from mcp_repo_mapper.models import (
    DependencyGraph,
    EntryPointCandidate,
    FileEntry,
    RepoScanResult,
)


def test_repo_scan_result_model() -> None:
    result = RepoScanResult(
        root="/repo",
        files=[FileEntry(path="app/main.py", kind="file")],
        languages=[],
        entry_points=[EntryPointCandidate(path="app/main.py", kind="python_main", confidence=0.9)],
        dependency_graph=DependencyGraph(nodes=[], edges=[]),
        frameworks=[],
    )

    assert result.root == "/repo"
    assert result.files[0].path == "app/main.py"
    assert result.entry_points[0].confidence == 0.9


def test_entry_point_confidence_must_be_between_zero_and_one() -> None:
    with pytest.raises(ValidationError):
        EntryPointCandidate(path="app/main.py", kind="python_main", confidence=1.5)
