from __future__ import annotations

from pathlib import Path


class WorkspaceError(Exception):
    """Raised when a path is outside the workspace or otherwise illegal."""


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve(self, relative: str) -> Path:
        raw = Path(relative)
        if relative.strip() == "" or raw.is_absolute():
            raise WorkspaceError("absolute_path")
        candidate = (self.root / raw).resolve()
        if not candidate.is_relative_to(self.root):
            raise WorkspaceError("path_outside_workspace")
        return candidate
