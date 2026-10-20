"""Проверка дословного копирования: сравнение текстов комплекта с материалами методиста (референсами проекта).
Тексты приводятся к списку слов, сравниваются шинглы по 8 слов. Модель не участвует.
Материал методиста хранится не текстом, а отпечатком: хэши его шинглов (восстановить текст по ним нельзя)."""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from app.config import get_settings
from app.models import Skeleton

SHINGLE = 8
FINGERPRINT_VERSION = 1
MIN_FRAGMENT_WORDS = 12
MAX_FRAGMENTS = 3
WORD = re.compile(r"[a-zа-яё0-9]+", re.IGNORECASE)

# Фразы, которые не считаются копированием: названия актов, заголовки разделов шаблона, типовые формулировки.
WHITELIST = [
    "федеральный закон об образовании в российской федерации",
    "об образовании в российской федерации",
    "дополнительная профессиональная программа повышения квалификации",
    "дополнительная общеобразовательная общеразвивающая программа",
    "итоговая аттестация",
    "самостоятельная работа",
    "самостоятельная работа слушателей",
    "промежуточная аттестация",
    "планируемые результаты обучения",
    "учебно тематический план",
    "организационно педагогические условия",
    "оценочные материалы",
    "список литературы и интернет ресурсов",
    "профессиональный стандарт",
    "трудовые функции",
]
_ACT = re.compile(r"\d+-фз|приказ[а-я]* [а-я ]{0,40}от \d{1,2}[ .]\S+ \d{4}[^.;]{0,20}№ ?\d+|№ ?\d+", re.IGNORECASE)


def _thresholds() -> Tuple[float, float]:
    s = get_settings()
    return s.copy_warn, s.copy_error


def _tokens(text: str) -> List[Tuple[str, int, int]]:
    return [(m.group(0).lower().replace("ё", "е"), m.start(), m.end()) for m in WORD.finditer(text)]


def _whitelist_mask(words: List[str]) -> List[bool]:
    mask = [False] * len(words)
    for phrase in WHITELIST:
        p = phrase.split()
        for i in range(len(words) - len(p) + 1):
            if words[i:i + len(p)] == p:
                for j in range(i, i + len(p)):
                    mask[j] = True
    return mask


def _mask_acts(text: str, tokens: List[Tuple[str, int, int]], mask: List[bool]) -> None:
    for m in _ACT.finditer(text):
        for k, (_, s, e) in enumerate(tokens):
            if s >= m.start() and e <= m.end():
                mask[k] = True


def _grams(text: str, n: int = SHINGLE) -> Tuple[List[Tuple[str, int, int]], List[Optional[tuple]]]:
    """Слова текста и шингл, начинающийся в каждой позиции (None, если в нём есть слова из белого списка)."""
    toks = _tokens(text)
    words = [t[0] for t in toks]
    mask = _whitelist_mask(words)
    _mask_acts(text, toks, mask)
    grams: List[Optional[tuple]] = []
    for i in range(len(words) - n + 1):
        grams.append(None if any(mask[i:i + n]) else tuple(words[i:i + n]))
    return toks, grams


def shingles(text: str, n: int = SHINGLE) -> set:
    return {g for g in _grams(text, n)[1] if g is not None}


def _hash(gram: tuple) -> str:
    return hashlib.blake2b(" ".join(gram).encode("utf-8"), digest_size=8).hexdigest()


def fingerprint(text: str) -> List[str]:
    """Отпечаток материала: отсортированные хэши его шинглов без повторов."""
    return sorted({_hash(g) for g in shingles(text)})


def _fragments(text: str, toks: List[Tuple[str, int, int]], grams: List[Optional[tuple]], ref: set) -> List[str]:
    hashes = [_hash(g) if g is not None else None for g in grams]
    out: List[str] = []
    i = 0
    while i < len(grams):
        if hashes[i] is not None and hashes[i] in ref:
            j = i
            while j + 1 < len(grams) and hashes[j + 1] is not None and hashes[j + 1] in ref:
                j += 1
            first, last = i, j + SHINGLE - 1
            if last - first + 1 >= MIN_FRAGMENT_WORDS:
                out.append(" ".join(text[toks[first][1]:toks[last][2]].split()))
            i = j + 1
        else:
            i += 1
    return out


def check_originality(items: List[Tuple[str, str]], references: Sequence[Union[str, List[str]]]) -> Dict[str, Any]:
    """references: тексты материалов или готовые отпечатки (fingerprint)."""
    warn, error = _thresholds()
    refs = [r for r in references if r and (not isinstance(r, str) or r.strip())]
    if not refs:
        return {"status": "ok", "checked": False, "message": "Материалов методиста нет, сравнивать не с чем.",
                "items": [], "warnings": 0, "errors": 0, "fragments": []}
    ref_set: set = set()
    for r in refs:
        ref_set.update(fingerprint(r) if isinstance(r, str) else r)
    rows: List[Dict[str, Any]] = []
    for item_id, text in items:
        toks, grams = _grams(text)
        valid = [g for g in grams if g is not None]
        hit = sum(1 for g in valid if _hash(g) in ref_set)
        share = hit / len(valid) if valid else 0.0
        status = "error" if share >= error else ("warn" if share >= warn else "ok")
        rows.append({"id": item_id, "share": round(share, 3), "status": status,
                     "fragments": _fragments(text, toks, grams, ref_set)[:MAX_FRAGMENTS] if hit else []})
    errors = sum(1 for r in rows if r["status"] == "error")
    warns = sum(1 for r in rows if r["status"] == "warn")
    status = "error" if errors else ("warn" if warns else "ok")
    flagged = sorted((r for r in rows if r["status"] != "ok"), key=lambda r: -r["share"])
    if status == "ok":
        message = f"Проверено элементов: {len(rows)}. Дословных совпадений с материалами методиста не найдено."
    else:
        message = (f"Проверено элементов: {len(rows)}. Сильное совпадение с материалами методиста: {errors}, заметное: {warns}. "
                   "Перепишите эти места своими словами.")
    return {"status": status, "checked": True, "message": message, "items": rows, "warnings": warns, "errors": errors,
            "fragments": [f for r in flagged for f in r["fragments"]][:5]}


def collect_items(sk: Skeleton, kit: Optional[Dict[str, Any]], lectures: Optional[List[Dict[str, Any]]],
                  include_code: bool = True) -> List[Tuple[str, str]]:
    items: List[Tuple[str, str]] = []
    if sk.goal:
        items.append(("Цель программы", sk.goal))
    for o in sk.outcomes:
        items.append((f"Результат {o.id}", o.text))
    for m in sk.modules:
        for t in m.topics:
            items.append((f"Тема {t.id}", t.title))
    for mod in (kit or {}).get("modules", []):
        for q in mod.get("questions", []):
            items.append((f"Вопрос {q['id']}", " ".join([q["text"]] + (list(q.get("options", [])) if include_code else []))))
        for t in mod.get("tasks", []):
            parts = [t["title"], t["description"], t.get("materials", "")] + [c["text"] for c in t.get("criteria", [])]
            items.append((f"Задание {t['id']}", " ".join(p for p in parts if p)))
    titles = {t.id: t.title for m in sk.modules for t in m.topics}
    for wm in ((kit or {}).get("workprograms") or {}).get("modules", []):
        for t in wm.get("topics", []):
            if t.get("summary"):
                items.append((f"Рабочая программа {titles.get(t.get('topicId'), t.get('topicId', ''))}", t["summary"]))
    for c in ((kit or {}).get("attestation") or {}).get("criteria", []):
        items.append(("Критерий аттестации", c["text"]))
    for rec in lectures or []:
        for lec in rec.get("lectures", []):
            tid = lec.get("topicId", "")
            for k, p in enumerate(lec.get("plan", []), 1):
                items.append((f"План лекции {tid}, этап {k}", f"{p.get('stage', '')}. {p.get('content', '')}"))
            for k, s in enumerate(lec.get("slides", []), 1):
                parts = [s.get("title", "")] + list(s.get("bullets", [])) + ([s.get("code", "")] if include_code else []) + [s.get("notes", "")]
                items.append((f"Слайд {tid}-{k}", " ".join(p for p in parts if p)))
            for k, q in enumerate(lec.get("checkQuestions", []), 1):
                items.append((f"Вопрос к лекции {tid}-{k}", q))
    return items
