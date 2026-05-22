from pathlib import Path

from mcp_repo_mapper.paths import normalize_repo_path


def test_normalize_repo_path_returns_absolute_path(tmp_path: Path) -> None:
    result = normalize_repo_path(str(tmp_path))

    assert result.is_absolute()
    assert result == tmp_path.resolve()


def test_normalize_repo_path_expands_user_home() -> None:
    result = normalize_repo_path("~")

    assert result.is_absolute()