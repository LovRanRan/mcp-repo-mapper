from typing import Literal

from pydantic import BaseModel, Field


class FileEntry(BaseModel):
    path: str
    kind: Literal["file", "directory"]


class LanguageBreakdown(BaseModel):
    language: str
    files: int
    bytes: int


class EntryPointCandidate(BaseModel):
    path: str
    kind: Literal["python_main", "fastapi", "package_script", "docker_cmd", "node_index"]
    confidence: float = Field(ge=0.0, le=1.0)


class DependencyEdge(BaseModel):
    source: str
    target: str
    import_type: Literal["import", "from_import"]


class DependencyGraph(BaseModel):
    nodes: list[str]
    edges: list[DependencyEdge]


class CircularDependency(BaseModel):
    cycle: list[str]


class DetectedFramework(BaseModel):
    name: str
    evidence: list[str]
    confidence: float = Field(ge=0.0, le=1.0)


class RepoScanResult(BaseModel):
    root: str
    files: list[FileEntry]
    languages: list[LanguageBreakdown]
    entry_points: list[EntryPointCandidate]
    dependency_graph: DependencyGraph
    frameworks: list[DetectedFramework]
