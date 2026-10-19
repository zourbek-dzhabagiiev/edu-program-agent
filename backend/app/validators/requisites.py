"""Поиск в тексте комплекта того, что агент заполнять не вправе (ФИО, подписи) и что нельзя считать подтверждённым
(акты, стандарты, ссылки). Модель не участвует."""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Tuple

MAX_FRAGMENT = 80

_PERSON = [
    re.compile(r"\b[А-ЯЁ][а-яё]+\s+[А-ЯЁ]\.\s?[А-ЯЁ]\."),
    re.compile(r"\b[А-ЯЁ]\.\s?[А-ЯЁ]\.\s?[А-ЯЁ][а-яё]{2,}"),
    re.compile(r"[Пп]одпись\s*:\s*[А-ЯЁ][а-яё]+"),
]
_MENTIONS = [
    re.compile(r"\b\d{1,3}-ФЗ\b"),
    re.compile(r"[Пп]риказ\w*(?:[^.\n]{0,40}(?:№\s*\d+|от\s+\d{1,2}\.\d{1,2}\.\d{2,4}))?"),
    re.compile(r"ГОСТ\s*Р?\s*[\d.\-]+"),
]
_STANDARD_CODE = re.compile(r"\b\d{2}\.\d{3}\b")
_URL = re.compile(r"https?://[^\s)\]»\"']+")


def _found(items: Iterable[Tuple[str, str]], patterns: List[re.Pattern]) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    for item_id, text in items:
        for pattern in patterns:
            for m in pattern.finditer(text):
                out.append({"id": item_id, "fragment": " ".join(m.group(0).split())[:MAX_FRAGMENT]})
    return out


def check_requisites(items: List[Tuple[str, str]]) -> Dict[str, Any]:
    found = _found(items, _PERSON)
    return {"status": "warn" if found else "ok", "checked": len(items), "found": found}


def find_unverified_mentions(items: List[Tuple[str, str]], confirmed_urls: Iterable[str] = ()) -> List[Dict[str, str]]:
    confirmed = {u.rstrip("/") for u in confirmed_urls}
    out = _found(items, _MENTIONS)
    for item_id, text in items:
        for m in _STANDARD_CODE.finditer(text):
            if "стандарт" in text[max(0, m.start() - 30):m.end() + 30].lower():
                out.append({"id": item_id, "fragment": m.group(0)})
        for m in _URL.finditer(text):
            url = m.group(0).rstrip(".,;")
            if url.rstrip("/") not in confirmed:
                out.append({"id": item_id, "fragment": url[:MAX_FRAGMENT]})
    return out
