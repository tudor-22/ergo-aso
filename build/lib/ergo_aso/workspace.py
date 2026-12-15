from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


PROJECT_DIR = ".ergo-aso"
PROJECT_FILE = "project.json"
STATE_FILE = "state.sqlite3"


@dataclass
class Workspace:
    root: Path
    project: dict[str, Any]

    @property
    def data_dir(self) -> Path:
        return self.root / PROJECT_DIR

    @property
    def db_path(self) -> Path:
        return self.data_dir / STATE_FILE

    @property
    def project_path(self) -> Path:
        return self.data_dir / PROJECT_FILE


def load_workspace(start: str | Path = ".", db: str | Path | None = None) -> Workspace:
    root = Path(start).expanduser().resolve()
    project_path = root / PROJECT_DIR / PROJECT_FILE
    project: dict[str, Any] = {}
    if project_path.exists():
        project = json.loads(project_path.read_text(encoding="utf-8"))
    workspace = Workspace(root=root, project=project)
    if db is not None:
        workspace = Workspace(root=workspace.root, project={**project, "_db_path": str(Path(db).expanduser().resolve())})
    return workspace


def effective_db_path(workspace: Workspace) -> Path:
    override = workspace.project.get("_db_path")
    return Path(override) if override else workspace.db_path


def create_workspace(
    root: str | Path,
    *,
    app_id: str | None = None,
    brand: str | None = None,
    concept: str | None = None,
    country: str = "us",
    seeds: list[str] | None = None,
) -> Workspace:
    workspace_root = Path(root).expanduser().resolve()
    data_dir = workspace_root / PROJECT_DIR
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / ".gitignore").write_text("*\n", encoding="utf-8")
    project = {
        "schema_version": 1,
        "app_id": app_id,
        "brand": brand,
        "concept": concept,
        "country": country.lower(),
        "seeds": seeds or ([concept] if concept else []),
    }
    project_path = data_dir / PROJECT_FILE
    project_path.write_text(json.dumps(project, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return load_workspace(workspace_root)

