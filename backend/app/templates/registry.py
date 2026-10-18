"""Шаблоны программ как данные: каждый файл *.json в этой папке описывает один шаблон. Новый шаблон = новый файл."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

TEMPLATES_DIR = Path(__file__).parent
REQUIRED = ("id", "title", "fullTitle", "documentKind", "sections", "selectionKeywords", "normativeBase",
            "issuedDocument", "requiresProfStandards", "defaults")


class TemplateError(ValueError):
    pass


def validate_template(data: Any, source: str) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise TemplateError(f"Шаблон {source}: ожидался объект JSON")
    missing = [f for f in REQUIRED if f not in data]
    if missing:
        raise TemplateError(f"Шаблон {source}: нет обязательных полей: {', '.join(missing)}")
    sections = data["sections"]
    if not isinstance(sections, list) or not sections:
        raise TemplateError(f"Шаблон {source}: поле sections должно быть непустым списком")
    numbers = []
    for s in sections:
        if not isinstance(s, dict) or not s.get("number") or not s.get("title") or "key" not in s:
            raise TemplateError(f"Шаблон {source}: у раздела нужны number, title и key (может быть null): {s}")
        numbers.append(s["number"])
    dup = sorted({n for n in numbers if numbers.count(n) > 1})
    if dup:
        raise TemplateError(f"Шаблон {source}: повторяются номера разделов: {', '.join(dup)}")
    return data


def load_templates(directory: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for path in sorted((directory or TEMPLATES_DIR).glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise TemplateError(f"Шаблон {path.name}: некорректный JSON ({e})") from e
        validate_template(data, path.name)
        if data["id"] in out:
            raise TemplateError(f"Шаблон {path.name}: id «{data['id']}» уже занят")
        out[data["id"]] = data
    out = dict(sorted(out.items(), key=lambda kv: (kv[1].get("order", 100), kv[0])))
    if not out:
        raise TemplateError("Не найдено ни одного шаблона программы")
    return out


@lru_cache(maxsize=1)
def _templates() -> Dict[str, Dict[str, Any]]:
    return load_templates()


def all_templates() -> List[Dict[str, Any]]:
    return list(_templates().values())


def get_template(template_id: Optional[str]) -> Dict[str, Any]:
    """Неизвестный или пустой id даёт повышение квалификации, как и раньше."""
    t = _templates()
    return t.get(template_id or "") or t["dpp_pk"]


def matching_templates(text: str) -> List[Dict[str, Any]]:
    """Шаблоны, чьи признаки встретились в тексте, в порядке приоритета (поле order)."""
    low = text.lower()
    return [t for t in all_templates() if any(w in low for w in t["selectionKeywords"])]


def first_keyword(template: Dict[str, Any], text: str) -> str:
    low = text.lower()
    return next(w for w in template["selectionKeywords"] if w in low)


def template_by_hint(kind_hint: Optional[str]) -> Optional[Dict[str, Any]]:
    return next((t for t in all_templates() if kind_hint and t.get("kindHint") == kind_hint), None)


def choose_template(text: str) -> Optional[str]:
    """Шаблон по признакам в тексте: id, если подошёл ровно один шаблон, иначе None."""
    found = matching_templates(text)
    return found[0]["id"] if len(found) == 1 else None
