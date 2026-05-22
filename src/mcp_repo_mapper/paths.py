from pathlib import Path


def normalize_repo_path(path: str) -> Path:
    return Path(path).expanduser().resolve()