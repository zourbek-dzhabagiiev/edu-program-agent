"""Загрузчик навыков: папка skills/<имя>/SKILL.md с YAML-заголовком (ключ: значение, списки «- элемент») и телом-инструкцией."""
from __future__ import annotations

import importlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List

SKILLS_DIR = Path(__file__).parent
REQUIRED = ("name", "description", "model", "inputs", "outputs", "checks")


class SkillError(ValueError):
    pass


@dataclass(frozen=True)
class Skill:
    meta: Dict[str, Any]
    body: str

    @property
    def name(self) -> str:
        return self.meta["name"]

    def check_functions(self) -> List[Callable]:
        return [resolve_check(ref) for ref in self.meta["checks"]]


def resolve_check(ref: str) -> Callable:
    module, _, func = ref.rpartition(".")
    try:
        return getattr(importlib.import_module(module), func)
    except (ImportError, AttributeError) as e:
        raise SkillError(f"Проверка «{ref}» не найдена") from e


def parse_skill(text: str, source: str = "SKILL.md") -> Skill:
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        raise SkillError(f"{source}: нет заголовка ---")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise SkillError(f"{source}: заголовок не закрыт ---") from None
    meta: Dict[str, Any] = {}
    key = None
    for raw in lines[1:end]:
        if not raw.strip():
            continue
        if raw.lstrip().startswith("- "):
            if key is None or not isinstance(meta.get(key), list):
                raise SkillError(f"{source}: элемент списка без ключа: {raw}")
            meta[key].append(raw.lstrip()[2:].strip())
            continue
        k, sep, v = raw.partition(":")
        if not sep:
            raise SkillError(f"{source}: строка заголовка без двоеточия: {raw}")
        key, v = k.strip(), v.strip()
        meta[key] = v if v else []
    missing = [f for f in REQUIRED if f not in meta]
    if missing:
        raise SkillError(f"{source}: нет полей заголовка: {', '.join(missing)}")
    return Skill(meta, "\n".join(lines[end + 1:]).lstrip("\n"))


_cache: Dict[str, Skill] = {}


def load_skill(name: str) -> Skill:
    if name not in _cache:
        path = SKILLS_DIR / name / "SKILL.md"
        if not path.is_file():
            raise SkillError(f"Навык «{name}» не найден: {path}")
        skill = parse_skill(path.read_text(encoding="utf-8"), f"{name}/SKILL.md")
        if skill.name != name:
            raise SkillError(f"{name}/SKILL.md: name «{skill.name}» не совпадает с папкой")
        _cache[name] = skill
    return _cache[name]


def all_skill_names() -> List[str]:
    return sorted(p.parent.name for p in SKILLS_DIR.glob("*/SKILL.md"))
