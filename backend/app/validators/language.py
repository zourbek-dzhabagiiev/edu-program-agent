"""Проверка языка: в тексте для методиста должна преобладать кириллица. Технические слова не считаются."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

MIN_LATIN_WORDS = 8
MIN_CYRILLIC_SHARE = 0.3

_FENCE = re.compile(r"```.*?```", re.DOTALL)
_INLINE = re.compile(r"`[^`]*`")
_URL = re.compile(r"https?://\S+|www\.\S+")
_EMAIL = re.compile(r"\S+@\S+\.\S+")
_WORD = re.compile(r"[A-Za-zА-Яа-яЁё0-9_.\-]+")
_CAMEL = re.compile(r"[a-z][A-Z]")
# код в условии вопроса записан без ограждения: строки в кавычках, содержимое скобок без кириллицы, присваивания, ключевые слова
_QUOTED = re.compile(r"'[^'\n]*'|\"[^\"\n]*\"")
_BRACKETS = re.compile(r"\{[^{}А-Яа-яЁё]*\}|\[[^\[\]А-Яа-яЁё]*\]|\([^()А-Яа-яЁё]*\)")
_ASSIGN = re.compile(r"\b\w+\s*[-+*/%]?=\s*\S+")
_KEYWORDS = frozenset("for in if else elif while def return import from print range len input int str float list dict set "
                      "True False None and or not class try except with as lambda pass break continue".split())


def _technical(word: str) -> bool:
    core = word.strip(".-")
    if "_" in core or re.search(r"[A-Za-z]\.[A-Za-z]", core) or _CAMEL.search(core):
        return True
    return bool(re.search(r"\d", core) and re.search(r"[A-Za-z]", core))


def strip_technical(text: str) -> str:
    text = _EMAIL.sub(" ", _URL.sub(" ", _INLINE.sub(" ", _FENCE.sub(" ", text))))
    text = _ASSIGN.sub(" ", _BRACKETS.sub(" ", _QUOTED.sub(" ", text)))
    return " ".join(w for w in _WORD.findall(text) if not _technical(w) and w not in _KEYWORDS)


def _counts(text: str) -> Tuple[int, int]:
    cyr = lat = 0
    for m in re.finditer(r"[A-Za-zА-Яа-яЁё]+", strip_technical(text)):
        if re.search(r"[А-Яа-яЁё]", m.group(0)):
            cyr += 1
        else:
            lat += 1
    return cyr, lat


def cyrillic_share(text: str) -> float:
    cyr, lat = _counts(text)
    return cyr / (cyr + lat) if cyr + lat else 1.0


def check_language(items: List[Tuple[str, str]]) -> Dict[str, Any]:
    flagged: List[Dict[str, Any]] = []
    for item_id, text in items:
        cyr, lat = _counts(text)
        if lat < MIN_LATIN_WORDS:
            continue
        share = cyr / (cyr + lat)
        if share < MIN_CYRILLIC_SHARE:
            flagged.append({"id": item_id, "share": round(share, 2), "sample": " ".join(text.split())[:80]})
    return {"status": "warn" if flagged else "ok", "checked": len(items), "flagged": flagged}
