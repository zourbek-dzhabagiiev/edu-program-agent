"""Проверка краткого содержания тем: все темы модуля есть, текст не пустой и не длиннее предела."""
from __future__ import annotations

from typing import Any, Dict, List

MAX_SUMMARY = 700


def check_summaries(data: Any, topic_ids: List[str]) -> List[str]:
    if not isinstance(data, dict) or not isinstance(data.get("topics"), list):
        return ["ожидался объект с полем topics"]
    errors: List[str] = []
    by_id: Dict[str, Any] = {}
    for t in data["topics"]:
        if isinstance(t, dict) and t.get("topicId") in topic_ids:
            by_id[t["topicId"]] = t
    for tid in topic_ids:
        t = by_id.get(tid)
        text = str(t.get("summary") or "").strip() if t else ""
        if not text:
            errors.append(f"Тема {tid}: нет краткого содержания")
        elif len(text) > MAX_SUMMARY:
            errors.append(f"Тема {tid}: содержание длиннее {MAX_SUMMARY} символов")
    return errors
