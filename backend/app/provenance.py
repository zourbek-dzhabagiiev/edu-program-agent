"""Происхождение элементов программы: кто их создал и чем они проверены. Уровни доверия видит методист."""
from __future__ import annotations

from typing import Any, Dict, List

from app.models import Request, Skeleton

CODE = "code"
MODEL = "model"
MODEL_REVIEWED = "model_reviewed"
METHODIST = "methodist"
REFERENCE = "reference"
REGISTRY = "registry"

LEVELS = (CODE, MODEL, MODEL_REVIEWED, METHODIST, REFERENCE, REGISTRY)

LABELS = {
    CODE: "Посчитано автоматически",
    MODEL: "Предложено агентом, проверено правилами",
    MODEL_REVIEWED: "Ключ подтверждён второй проверкой",
    METHODIST: "Изменено вами",
    REFERENCE: "Из ваших материалов",
    REGISTRY: "Проверено по справочнику",
}


def _norm(s: str) -> str:
    return " ".join((s or "").lower().split())


def stamp_skeleton(sk: Skeleton, request: Request) -> None:
    """Проставляет происхождение после построения каркаса: темы, названные в материалах методиста, помечаются как взятые оттуда."""
    from_files = {_norm(t) for t in request.reference_topics}
    for m in sk.modules:
        for t in m.topics:
            t.provenance = REFERENCE if _norm(t.title) in from_files else MODEL
    for c in sk.competencies:
        if c.provenance != CODE:
            c.provenance = MODEL


def apply_methodist_edits(old: Skeleton, new: Skeleton) -> None:
    """Сохраняет происхождение неизменённых элементов и ставит «Изменено вами» на всё, что методист поправил или добавил.
    Значения происхождения из присланного клиентом каркаса не доверяются."""
    new.goal_provenance = old.goal_provenance if new.goal == old.goal else METHODIST

    old_o = {o.id: o for o in old.outcomes}
    for o in new.outcomes:
        prev = old_o.get(o.id)
        o.provenance = prev.provenance if prev and (prev.text, prev.kind) == (o.text, o.kind) else METHODIST

    old_m = {m.id: m for m in old.modules}
    old_t = {t.id: t for m in old.modules for t in m.topics}
    for m in new.modules:
        pm = old_m.get(m.id)
        m.provenance = pm.provenance if pm and pm.title == m.title else METHODIST
        for t in m.topics:
            pt = old_t.get(t.id)
            if pt is None:
                t.provenance = t.hours_provenance = METHODIST
                continue
            same = (pt.title, pt.outcome_ids) == (t.title, t.outcome_ids)
            t.provenance = pt.provenance if same else METHODIST
            t.hours_provenance = pt.hours_provenance if pt.hours.to_dict() == t.hours.to_dict() else METHODIST

    old_c = {c.id: c for c in old.competencies}
    for c in new.competencies:
        pc = old_c.get(c.id)
        same = pc is not None and (pc.title, pc.outcome_ids, pc.labor_function_note) == (c.title, c.outcome_ids, c.labor_function_note)
        c.provenance = pc.provenance if same else METHODIST
        if pc is not None:
            c.standard, c.labor_functions, c.labor_functions_source = pc.standard, list(pc.labor_functions), pc.labor_functions_source
        else:
            c.standard, c.labor_functions, c.labor_functions_source = "", [], ""

    pa, na = old.attestation, new.attestation
    na.provenance = pa.provenance if (pa.form, pa.hours) == (na.form, na.hours) else METHODIST


def stamp_kit(kit: Dict[str, Any]) -> None:
    """Вопросы, задания, итоговый тест и критерии аттестации. Ключ вопроса «подтверждён», если модуль прошёл второй проход и сомнений нет."""
    for m in kit.get("modules", []):
        reviewed = bool(m.get("reviewed"))
        for q in m.get("questions", []) + m.get("quarantined", []):
            if q.get("provenance") != METHODIST:
                q["provenance"] = MODEL_REVIEWED if reviewed and not q.get("review") else MODEL
        for t in m.get("tasks", []):
            if t.get("provenance") != METHODIST:
                t["provenance"] = MODEL
    if kit.get("attestation"):
        kit["attestation"]["provenance"] = MODEL
    if kit.get("finalTest"):
        kit["finalTest"]["provenance"] = CODE


def skeleton_provenances(sk: Skeleton) -> List[str]:
    out = [sk.goal_provenance, sk.attestation.provenance]
    out += [c.provenance for c in sk.competencies]
    out += [o.provenance for o in sk.outcomes]
    for m in sk.modules:
        out.append(m.provenance)
        for t in m.topics:
            out += [t.provenance, t.hours_provenance]
    return out
