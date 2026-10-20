"""Ограничения на каркас, который присылает клиент при правке. Дают понятный текст вместо падения или раздутого файла."""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

from app.textsafe import clean_text

MAX_GOAL = 2000
MAX_OUTCOME = 600
MAX_TITLE = 300
MAX_OUTCOMES = 40
MAX_COMPETENCIES = 20
MAX_MODULES = 20
MAX_TOPICS = 60
MAX_HOURS = 999
ID = re.compile(r"^[\wА-Яа-яЁё-]{1,20}$")
HOUR_KEYS = ("lec", "pr", "lab", "srs")


TEXT_KEYS = ("goal", "text", "title", "laborFunctionNote")


def _clean_strings(obj: Any) -> None:
    """Текстовые поля каркаса очищаются на месте до проверок длины; идентификаторы не трогаются."""
    if isinstance(obj, dict):
        for key, value in list(obj.items()):
            if isinstance(value, str):
                if key in TEXT_KEYS:
                    obj[key] = clean_text(value)
            else:
                _clean_strings(value)
    elif isinstance(obj, list):
        for item in obj:
            _clean_strings(item)


def _long(value: Any, limit: int) -> bool:
    return isinstance(value, str) and len(value) > limit


def _not_text(d: Dict[str, Any], key: str) -> bool:
    return key in d and d[key] is not None and not isinstance(d[key], str)


def _bad_id(value: Any) -> bool:
    return not isinstance(value, str) or not ID.match(value)


def _bad_hours(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return True
    return not 0 <= value <= MAX_HOURS or value != int(value)


def validate_skeleton_payload(d: Dict[str, Any]) -> Optional[str]:
    if not isinstance(d, dict):
        return "Каркас должен быть объектом"
    _clean_strings(d)
    if d.get("goal") is None:
        d["goal"] = ""
    if _not_text(d, "goal"):
        return "Цель должна быть текстом"
    if _long(d.get("goal"), MAX_GOAL):
        return f"Цель длиннее {MAX_GOAL} знаков"
    for name, key, limit in (("результатов", "outcomes", MAX_OUTCOMES), ("компетенций", "competencies", MAX_COMPETENCIES),
                             ("модулей", "modules", MAX_MODULES)):
        if len(d.get(key) or []) > limit:
            return f"Больше {limit} {name}"
    for o in d.get("outcomes") or []:
        if not isinstance(o, dict):
            return "Результат записан неверно"
        if "id" in o and _bad_id(o["id"]):
            return f"Неверный идентификатор результата «{str(o.get('id'))[:30]}»"
        if o.get("text") is None:
            o["text"] = ""
        if _not_text(o, "text"):
            return "Формулировка результата должна быть текстом"
        if _long(o.get("text"), MAX_OUTCOME):
            return f"Формулировка результата {o.get('id', '?')} длиннее {MAX_OUTCOME} знаков"
    for c in d.get("competencies") or []:
        if not isinstance(c, dict):
            return "Компетенция записана неверно"
        if "id" in c and _bad_id(c["id"]):
            return f"Неверный идентификатор компетенции «{str(c.get('id'))[:30]}»"
        if _long(c.get("title"), MAX_TITLE):
            return f"Название компетенции {c.get('id', '?')} длиннее {MAX_TITLE} знаков"
    total_topics = 0
    for number, m in enumerate(d.get("modules") or [], 1):
        if not isinstance(m, dict):
            return f"Модуль {number} записан неверно"
        if "id" in m and _bad_id(m["id"]):
            return f"Неверный идентификатор модуля {number}"
        if _long(m.get("title"), MAX_TITLE):
            return f"Название модуля {number} длиннее {MAX_TITLE} знаков"
        if "plannedHours" in m and _bad_hours(m["plannedHours"]):
            return f"Часы модуля {number} должны быть целым числом от 0 до {MAX_HOURS}"
        topics = m.get("topics") or []
        total_topics += len(topics)
        if total_topics > MAX_TOPICS:
            return f"Больше {MAX_TOPICS} тем"
        for k, t in enumerate(topics, 1):
            where = f"(модуль {number}, тема {k})"
            if not isinstance(t, dict):
                return f"Тема записана неверно {where}"
            if "id" in t and _bad_id(t["id"]):
                return f"Неверный идентификатор темы {where}"
            if t.get("title") is None:
                t["title"] = ""
            if _not_text(t, "title"):
                return f"Название темы должно быть текстом {where}"
            if _long(t.get("title"), MAX_TITLE):
                return f"Название темы длиннее {MAX_TITLE} знаков {where}"
            hours = t.get("hours") or {}
            if not isinstance(hours, dict) or any(_bad_hours(hours[key]) for key in HOUR_KEYS if key in hours):
                return f"Часы темы должны быть целыми числами от 0 до {MAX_HOURS} {where}"
    att = d.get("attestation")
    if isinstance(att, dict) and "hours" in att and _bad_hours(att["hours"]):
        return f"Часы аттестации должны быть целым числом от 0 до {MAX_HOURS}"
    return None
