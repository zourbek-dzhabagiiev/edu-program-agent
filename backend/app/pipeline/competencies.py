"""Карта компетенций: каждый результат входит ровно в одну компетенцию. Модель предлагает группы, код чинит."""
from __future__ import annotations

import re
from typing import Dict, List, Optional

from app.models import Competency, Skeleton

CODE = "code"


def _module_title(title: str) -> str:
    return re.sub(r"^Модуль\s*\d+\.\s*", "", title or "").strip()


def _first_module_of(sk: Skeleton) -> Dict[str, Optional[int]]:
    first: Dict[str, Optional[int]] = {o.id: None for o in sk.outcomes}
    for i, m in enumerate(sk.modules):
        for t in m.topics:
            for oid in t.outcome_ids:
                if oid in first and first[oid] is None:
                    first[oid] = i
    return first


def normalize_competencies(sk: Skeleton) -> List[str]:
    """Чинит компетенции на месте, возвращает пометки для методиста."""
    notes: List[str] = []
    known = {o.id for o in sk.outcomes}
    given = bool(sk.competencies)
    assigned: set = set()

    for c in sk.competencies:
        kept = []
        for oid in c.outcome_ids:
            if oid in known and oid not in assigned:
                kept.append(oid)
                assigned.add(oid)
        c.outcome_ids = kept
    sk.competencies = [c for c in sk.competencies if c.outcome_ids]

    missing = [o.id for o in sk.outcomes if o.id not in assigned]
    if missing:
        first = _first_module_of(sk)
        by_module: Dict[int, Competency] = {}
        for oid in missing:
            idx = first[oid]
            if idx is None:
                if sk.competencies:
                    sk.competencies[-1].outcome_ids.append(oid)
                    continue
                idx = len(sk.modules) - 1 if sk.modules else 0
            comp = by_module.get(idx)
            if comp is None:
                title = _module_title(sk.modules[idx].title) if idx < len(sk.modules) else ""
                comp = Competency(id="", title=title, provenance=CODE)
                by_module[idx] = comp
            comp.outcome_ids.append(oid)
        sk.competencies.extend(by_module[i] for i in sorted(by_module))
        if given:
            notes.append("Часть результатов не вошла ни в одну компетенцию, программа добавила их по модулям. Проверьте карту компетенций.")
        else:
            notes.append("Компетенции сгруппированы программой по модулям: уточните формулировки.")

    for n, c in enumerate(sk.competencies, 1):
        c.id = f"К{n}"
        if not c.title.strip():
            c.title = f"Компетенция {n} (уточните формулировку)"
    return notes
