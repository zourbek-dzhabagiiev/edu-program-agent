"""Папка проекта data/projects/{id}/: запрос, каркас, расход. Запись атомарная."""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any


class ProjectStore:
    def __init__(self, root: Path):
        self.root = root

    def new_id(self) -> str:
        return uuid.uuid4().hex[:8]

    def dir(self, project_id: str) -> Path:
        d = self.root / project_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def write(self, project_id: str, name: str, data: Any) -> None:
        path = self.dir(project_id) / name
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
