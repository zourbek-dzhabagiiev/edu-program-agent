"""Папка проекта data/projects/{id}/: запрос, каркас, расход. Запись атомарная, папки 0700, файлы 0600."""
from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any, List

from app.validators.originality import FINGERPRINT_VERSION, fingerprint

from .files import atomic_write_json, atomic_write_text

PRIVATE_DIR = 0o700
ID_RE = re.compile(r"[0-9a-f]{8}")


class CorruptFile(ValueError):
    """Файл проекта не читается как JSON. Он не переименовывается: это данные методиста."""

    def __init__(self, project_id: str, name: str):
        super().__init__(f"Файл {name} проекта {project_id} повреждён")
        self.project_id = project_id
        self.name = name


def _number(p: Path) -> int:
    stem = p.name.split(".")[0]
    return int(stem) if stem.isdigit() else 0


class ProjectStore:
    def __init__(self, root: Path):
        self.root = root

    def new_id(self) -> str:
        return uuid.uuid4().hex[:8]

    @staticmethod
    def valid_id(project_id: str) -> bool:
        """Номер проекта: 8 шестнадцатеричных знаков. Всё прочее (в том числе «..» и пути) отклоняется до обращения к диску."""
        return bool(ID_RE.fullmatch(project_id))

    def dir(self, project_id: str) -> Path:
        d = self.root / project_id
        d.mkdir(mode=PRIVATE_DIR, parents=True, exist_ok=True)
        return d

    def references_dir(self, project_id: str) -> Path:
        d = self.dir(project_id) / "references"
        d.mkdir(mode=PRIVATE_DIR, exist_ok=True)
        return d

    def write(self, project_id: str, name: str, data: Any) -> None:
        atomic_write_json(self.dir(project_id) / name, data)

    def read(self, project_id: str, name: str) -> Any:
        path = self.root / project_id / name
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise CorruptFile(project_id, name) from e

    def read_lectures(self, project_id: str) -> list:
        """Планы лекций всех модулей проекта (lectures_<moduleId>.json) в порядке имён файлов."""
        folder = self.root / project_id
        if not folder.is_dir():
            return []
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("lectures_*.json"))]

    def read_reference_texts(self, project_id: str) -> list:
        """Извлечённые тексты референсов (references/<n>.txt) по порядку. Они живут только до конца приёма запроса."""
        folder = self.root / project_id / "references"
        if not folder.is_dir():
            return []
        return [p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.txt"), key=_number)]

    def write_reference_prints(self, project_id: str, texts: List[str]) -> None:
        """Отпечатки материалов для проверки копирования: references/<n>.fp.json."""
        if not texts:
            return
        folder = self.references_dir(project_id)
        for n, t in enumerate(texts, 1):
            atomic_write_json(folder / f"{n}.fp.json", {"version": FINGERPRINT_VERSION, "shingles": fingerprint(t)})

    def read_reference_prints(self, project_id: str) -> List[List[str]]:
        """Отпечатки по возрастанию номера. У старых проектов (только <n>.txt) отпечаток считается на лету, файл не трогается."""
        folder = self.root / project_id / "references"
        if not folder.is_dir():
            return []
        numbers = sorted({_number(p) for p in folder.iterdir() if p.name.endswith((".fp.json", ".txt"))})
        out: List[List[str]] = []
        for n in numbers:
            fp, txt = folder / f"{n}.fp.json", folder / f"{n}.txt"
            if fp.is_file():
                out.append(list(json.loads(fp.read_text(encoding="utf-8")).get("shingles", [])))
            elif txt.is_file():
                out.append(fingerprint(txt.read_text(encoding="utf-8")))
        return out

    def delete_reference_texts(self, project_id: str) -> int:
        folder = self.root / project_id / "references"
        if not folder.is_dir():
            return 0
        removed = 0
        for p in folder.glob("*.txt"):
            p.unlink(missing_ok=True)
            removed += 1
        return removed

    def ids_with(self, name: str) -> list:
        if not self.root.is_dir():
            return []
        return [d.name for d in self.root.iterdir() if (d / name).is_file()]
