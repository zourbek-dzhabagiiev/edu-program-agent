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

    def read(self, project_id: str, name: str) -> Any:
        path = self.root / project_id / name
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def read_lectures(self, project_id: str) -> list:
        """Планы лекций всех модулей проекта (lectures_<moduleId>.json) в порядке имён файлов."""
        folder = self.root / project_id
        if not folder.is_dir():
            return []
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("lectures_*.json"))]

    def read_reference_texts(self, project_id: str) -> list:
        """Извлечённые тексты референсов проекта (references/<n>.txt) по порядку."""
        folder = self.root / project_id / "references"
        if not folder.is_dir():
            return []
        return [p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.txt"), key=lambda p: int(p.stem) if p.stem.isdigit() else 0)]

    def write_reference_texts(self, project_id: str, texts: list) -> None:
        if not texts:
            return
        folder = self.dir(project_id) / "references"
        folder.mkdir(exist_ok=True)
        for n, t in enumerate(texts, 1):
            (folder / f"{n}.txt").write_text(t, encoding="utf-8")

    def ids_with(self, name: str) -> list:
        if not self.root.is_dir():
            return []
        return [d.name for d in self.root.iterdir() if (d / name).is_file()]
