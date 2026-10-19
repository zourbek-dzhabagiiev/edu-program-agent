"""Шаблоны программ как данные: каждый файл *.json в этой папке описывает один шаблон. Новый шаблон = новый файл."""
from __future__ import annotations

import json
import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

TEMPLATES_DIR = Path(__file__).parent
REQUIRED = ("id", "title", "fullTitle", "documentKind", "sections", "selectionKeywords", "normativeBase",
            "issuedDocument", "requiresProfStandards", "defaults")
SECTION_KEYS = frozenset({"goal", "audience", "form", "volume", "outcomes", "plan", "thematic", "attestation", "basis",
                          "document", "staff", "calendar", "methods", "literature"})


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
        if s["key"] is not None and s["key"] not in SECTION_KEYS:
            raise TemplateError(f"Шаблон {source}: неизвестный ключ раздела «{s['key']}» (допустимы: {', '.join(sorted(SECTION_KEYS))} или null)")
        numbers.append(s["number"])
    dup = sorted({n for n in numbers if numbers.count(n) > 1})
    if dup:
        raise TemplateError(f"Шаблон {source}: повторяются номера разделов: {', '.join(dup)}")
    for act in data["normativeBase"]:
        if not isinstance(act, dict) or not act.get("title") or act.get("status") not in ("confirmed", "unconfirmed"):
            raise TemplateError(f"Шаблон {source}: у акта нужны title и status (confirmed или unconfirmed): {act}")
        if act["status"] == "confirmed" and not (act.get("source") and act.get("checkedAt")):
            raise TemplateError(f"Шаблон {source}: акт «{act['title'][:50]}» подтверждён без ссылки на источник и даты сверки")
    if data.get("normativePlacement", "section") not in ("section", "preamble"):
        raise TemplateError(f"Шаблон {source}: normativePlacement должен быть section или preamble")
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


# ---- Справочник профстандартов: данные лежат в templates/reference/, чтобы load_templates не принимал их за шаблон ----
PROFSTANDARDS_FILE = TEMPLATES_DIR / "reference" / "profstandards.json"
PS_REQUIRED = ("code", "title", "order", "laborFunctions", "source", "checkedAt", "checkedBy")
STANDARD_CODE_RE = re.compile(r"^\d{2}\.\d{3}$")
FUNCTION_CODE_RE = re.compile(r"^[A-Z]/\d{2}\.\d$")
DATE_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")


class ProfStandardError(ValueError):
    pass


def parse_date(value: Any) -> Optional[date]:
    m = DATE_RE.match(value) if isinstance(value, str) else None
    if not m:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def is_valid_on(record: Dict[str, Any], day: date) -> bool:
    """validFrom включительно, validUntil исключительно: так реестр Минтруда называет «дату окончания действия»."""
    start, end = parse_date(record.get("validFrom")), parse_date(record.get("validUntil"))
    return (start is None or start <= day) and (end is None or day < end)


def validate_profstandards(data: Any, source: str) -> List[Dict[str, Any]]:
    if not isinstance(data, dict) or not isinstance(data.get("standards"), list) or not data["standards"]:
        raise ProfStandardError(f"Справочник {source}: ожидался объект {{\"standards\": [...]}} с непустым списком")
    seen = set()
    for rec in data["standards"]:
        if not isinstance(rec, dict):
            raise ProfStandardError(f"Справочник {source}: запись должна быть объектом: {rec!r}")
        label = f"{rec.get('code', '?')} ({rec.get('order', '?')})"
        missing = [f for f in PS_REQUIRED if not rec.get(f)]
        if missing:
            raise ProfStandardError(f"Справочник {source}: у записи {label} нет полей: {', '.join(missing)}")
        if not STANDARD_CODE_RE.match(rec["code"]):
            raise ProfStandardError(f"Справочник {source}: код стандарта {rec['code']!r} не вида 06.001")
        for f in ("validFrom", "validUntil", "checkedAt"):
            if rec.get(f) is not None and parse_date(rec[f]) is None:
                raise ProfStandardError(f"Справочник {source}: у записи {label} дата {f} не вида ДД.ММ.ГГГГ")
        if (rec["code"], rec["order"]) in seen:
            raise ProfStandardError(f"Справочник {source}: запись {label} повторяется")
        seen.add((rec["code"], rec["order"]))
        codes = set()
        for fn in rec["laborFunctions"]:
            if not isinstance(fn, dict) or not FUNCTION_CODE_RE.match(str(fn.get("code", ""))) or not fn.get("title"):
                raise ProfStandardError(f"Справочник {source}: у записи {label} неверная трудовая функция: {fn!r}")
            if fn["code"] in codes:
                raise ProfStandardError(f"Справочник {source}: у записи {label} код {fn['code']} повторяется")
            codes.add(fn["code"])
    return data["standards"]


def load_profstandards(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    path = path or PROFSTANDARDS_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ProfStandardError(f"Справочник {path.name}: некорректный JSON ({e})") from e
    return validate_profstandards(data, path.name)


@lru_cache(maxsize=1)
def _profstandards() -> List[Dict[str, Any]]:
    return load_profstandards()


def all_profstandards() -> List[Dict[str, Any]]:
    return list(_profstandards())
