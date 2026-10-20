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
            "issuedDocument", "requiresProfStandards", "defaults", "documentNote", "approvalBlock")
OPTIONAL = ("order", "kindHint", "hintReason", "normativePlacement", "default")
SECTION_KEYS = frozenset({"goal", "audience", "form", "volume", "outcomes", "plan", "thematic", "attestation", "basis",
                          "document", "staff", "calendar", "methods", "literature", "annotation", "competencies",
                          "equipment", "organization", "resources"})
MANDATORY_SECTIONS = ("goal", "outcomes", "plan", "thematic", "volume", "attestation")
ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,30}$")
NUMBER_RE = re.compile(r"^\d+(\.\d+)*$")


class TemplateError(ValueError):
    pass


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def template_problems(data: Dict[str, Any]) -> List[str]:
    """Все нарушения схемы шаблона, по строке на каждое."""
    from app.models.request import ASKABLE_FIELDS

    out: List[str] = []
    missing = [f for f in REQUIRED if f not in data]
    if missing:
        out.append(f"нет обязательных полей: {', '.join(missing)}")
    known = set(REQUIRED) | set(OPTIONAL)
    for name in data:
        if name not in known:
            out.append(f"неизвестное поле «{name}» (опечатка?), допустимы: {', '.join(sorted(known))}")
    if "id" in data and not (isinstance(data["id"], str) and ID_RE.match(data["id"])):
        out.append("id: строка из латинских букв, цифр и «_», начинается с буквы")
    for f in ("title", "fullTitle", "documentKind", "issuedDocument"):
        if f in data and not _text(data[f]):
            out.append(f"{f}: нужна непустая строка")
    if "documentNote" in data and not isinstance(data["documentNote"], str):
        out.append("documentNote: нужна строка")
    for f in ("approvalBlock", "requiresProfStandards"):
        if f in data and not isinstance(data[f], bool):
            out.append(f"{f}: нужно true или false")
    if "default" in data and not isinstance(data["default"], bool):
        out.append("default: нужно true или false")
    if "order" in data and (not isinstance(data["order"], int) or isinstance(data["order"], bool)):
        out.append("order: нужно целое число")
    for f in ("kindHint", "hintReason"):
        if f in data and not _text(data[f]):
            out.append(f"{f}: нужна непустая строка")
    kw = data.get("selectionKeywords")
    if "selectionKeywords" in data:
        if not isinstance(kw, list) or not kw or not all(_text(w) for w in kw):
            out.append("selectionKeywords: нужен непустой список непустых строк")
        elif any(w != w.lower() for w in kw):
            out.append("selectionKeywords: слова пишутся в нижнем регистре")
    if "normativeBase" in data:
        out.extend(_normative_problems(data["normativeBase"]))
    if data.get("normativePlacement", "section") not in ("section", "preamble"):
        out.append("normativePlacement: должен быть section или preamble")
    if "defaults" in data:
        out.extend(_defaults_problems(data["defaults"], ASKABLE_FIELDS))
    if "sections" in data:
        out.extend(_section_problems(data["sections"], data.get("documentNote")))
    return out


def _normative_problems(base: Any) -> List[str]:
    if not isinstance(base, list):
        return ["normativeBase: нужен список актов"]
    out: List[str] = []
    for act in base:
        if not isinstance(act, dict) or not act.get("title") or act.get("status") not in ("confirmed", "unconfirmed"):
            out.append(f"normativeBase: у акта нужны title и status (confirmed или unconfirmed): {act}")
        elif act["status"] == "confirmed" and not (act.get("source") and act.get("checkedAt")):
            out.append(f"normativeBase: акт «{str(act['title'])[:50]}» подтверждён без ссылки на источник и даты сверки")
    return out


def _defaults_problems(defaults: Any, fields: Any) -> List[str]:
    if not isinstance(defaults, dict):
        return ["defaults: нужен объект"]
    out = [f"defaults: нет значения для «{f}»" for f in fields if f not in defaults]
    out += [f"defaults.{k}: нужна непустая строка" for k, v in defaults.items() if not _text(v)]
    vol = defaults.get("volume")
    if _text(vol) and not (vol.strip().isdigit() and 16 <= int(vol) <= 500):
        out.append("defaults.volume: целое число часов строкой от 16 до 500")
    return out


def _section_problems(sections: Any, note: Any) -> List[str]:
    if not isinstance(sections, list) or not sections:
        return ["sections: нужен непустой список"]
    out: List[str] = []
    numbers: List[str] = []
    keys: List[str] = []
    for s in sections:
        if not isinstance(s, dict) or "key" not in s or not _text(s.get("title")) or not _text(s.get("number")):
            out.append(f"sections: у раздела нужны number, title и key (может быть null): {s}")
            continue
        if not NUMBER_RE.match(s["number"]):
            out.append(f"sections: number «{s['number']}» не вида 1 или 1.2")
        if s["key"] is not None and s["key"] not in SECTION_KEYS:
            out.append(f"sections: неизвестный ключ раздела «{s['key']}» (допустимы: {', '.join(sorted(SECTION_KEYS))} или null)")
        numbers.append(s["number"])
        if s["key"] is not None:
            keys.append(s["key"])
    dup = sorted({n for n in numbers if numbers.count(n) > 1})
    if dup:
        out.append(f"sections: повторяются номера разделов: {', '.join(dup)}")
    dup_keys = sorted({k for k in keys if keys.count(k) > 1})
    if dup_keys:
        out.append(f"sections: ключ раздела повторяется: {', '.join(dup_keys)}")
    lost = [k for k in MANDATORY_SECTIONS if k not in keys]
    if lost:
        out.append(f"sections: нет обязательных разделов с ключами: {', '.join(lost)}")
    if "document" in keys and not _text(note):
        out.append("documentNote: нужен текст, потому что в шаблоне есть раздел «document»")
    return out


def validate_template(data: Any, source: str) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise TemplateError(f"Шаблон {source}: ожидался объект JSON")
    problems = template_problems(data)
    if problems:
        raise TemplateError("\n".join(f"Шаблон {source}: {p}" for p in problems))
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
    defaults = [i for i, t in out.items() if t.get("default")]
    if len(defaults) != 1:
        raise TemplateError("Шаблон по умолчанию (поле default: true) должен быть ровно один, найдено: "
                            + (", ".join(defaults) or "ни одного"))
    hints = [t["kindHint"] for t in out.values() if t.get("kindHint")]
    dup = sorted({h for h in hints if hints.count(h) > 1})
    if dup:
        raise TemplateError(f"Поле kindHint повторяется у разных шаблонов: {', '.join(dup)}")
    return out


@lru_cache(maxsize=1)
def _templates() -> Dict[str, Dict[str, Any]]:
    return load_templates()


def all_templates() -> List[Dict[str, Any]]:
    return list(_templates().values())


def default_template_id() -> str:
    return next(i for i, t in _templates().items() if t.get("default"))


def get_template(template_id: Optional[str]) -> Dict[str, Any]:
    """Неизвестный или пустой id даёт шаблон по умолчанию."""
    t = _templates()
    return t.get(template_id or "") or t[default_template_id()]


def matching_templates(text: str) -> List[Dict[str, Any]]:
    """Шаблоны, чьи признаки встретились в тексте, в порядке приоритета (поле order)."""
    low = text.lower()
    return [t for t in all_templates() if any(w in low for w in t["selectionKeywords"])]


def first_keyword(template: Dict[str, Any], text: str) -> str:
    """Признак шаблона, как он написан в запросе: основа слова («стажировк») дополняется до целого слова."""
    low = text.lower()
    for w in template["selectionKeywords"]:
        i = low.find(w)
        if i < 0:
            continue
        if len(low) != len(text):
            return w
        start, end = i, i + len(w)
        while start > 0 and text[start - 1].isalnum():
            start -= 1
        while end < len(text) and text[end].isalnum():
            end += 1
        return text[start:end]
    return ""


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
