"""Карта компетенций: компетенция -> результат -> темы, вопросы, задания, итоговый тест, критерии аттестации. Только код."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.config import get_settings
from app.models import Skeleton

KIND_NAMES = {"knowledge": "Знание", "ability": "Умение", "skill": "Навык"}
STATUS_ORDER = {"ok": 0, "todo": 1, "error": 2}


def _standard_view(c: Any, candidates: Optional[List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Профстандарт компетенции для таблицы: код, название, функции с названиями, источник и статус «подтверждён»."""
    cand = next((x for x in candidates or [] if x["code"] == c.standard), None) if c.standard and c.labor_functions else None
    titles = {f["code"]: f["title"] for f in cand["functions"]} if cand else {}
    return {"standardTitle": cand["title"] if cand else "",
            "laborFunctionDetails": [{"code": x, "title": titles.get(x, "")} for x in c.labor_functions],
            "laborFunctionsSource": c.labor_functions_source,
            "laborFunctionsStatus": "confirmed" if cand and c.labor_functions_source in ("reference", "registry") else ""}


def build_competency_map(sk: Skeleton, kit: Optional[Dict[str, Any]] = None,
                         lectures: Optional[List[Dict[str, Any]]] = None,
                         candidates: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    need = get_settings().min_items_per_outcome
    outcomes = {o.id: o for o in sk.outcomes}
    topics: Dict[str, List[Dict[str, str]]] = {oid: [] for oid in outcomes}
    for m in sk.modules:
        for t in m.topics:
            for oid in t.outcome_ids:
                if oid in topics:
                    topics[oid].append({"id": t.id, "title": t.title, "moduleId": m.id})

    lecture_topics: Dict[str, List[str]] = {oid: [] for oid in outcomes}
    for r in lectures or []:
        for lec in r.get("lectures") or []:
            for sl in lec.get("slides") or []:
                for oid in sl.get("outcomeIds") or []:
                    if oid in lecture_topics and lec.get("topicId") not in lecture_topics[oid]:
                        lecture_topics[oid].append(lec.get("topicId"))

    questions: Dict[str, List[str]] = {oid: [] for oid in outcomes}
    tasks: Dict[str, List[str]] = {oid: [] for oid in outcomes}
    final: Dict[str, List[str]] = {oid: [] for oid in outcomes}
    criteria: Dict[str, List[int]] = {oid: [] for oid in outcomes}
    if kit:
        by_id = {}
        for m in kit.get("modules", []):
            for q in m.get("questions", []):
                by_id[q["id"]] = q
                if q.get("outcomeId") in questions:
                    questions[q["outcomeId"]].append(q["id"])
            for t in m.get("tasks", []):
                for oid in dict.fromkeys(t.get("outcomeIds", [])):
                    if oid in tasks:
                        tasks[oid].append(t.get("id") or t.get("title", ""))
        for qid in (kit.get("finalTest") or {}).get("questionIds", []):
            oid = (by_id.get(qid) or {}).get("outcomeId")
            if oid in final:
                final[oid].append(qid)
        for n, c in enumerate((kit.get("attestation") or {}).get("criteria", []), 1):
            for oid in c.get("outcomeIds", []):
                if oid in criteria:
                    criteria[oid].append(n)

    comps: List[Dict[str, Any]] = []
    with_topic = enough = 0
    for c in sk.competencies:
        rows = []
        for oid in c.outcome_ids:
            o = outcomes.get(oid)
            if o is None:
                continue
            means = len(questions[oid]) + len(tasks[oid])
            problems: List[str] = []
            if not topics[oid]:
                problems.append("не раскрыт ни в одной теме")
            if kit is not None and means < need:
                problems.append(f"проверяется средствами: {means} из {need}")
            status = "error" if problems else ("todo" if kit is None else "ok")
            with_topic += bool(topics[oid])
            enough += kit is not None and means >= need
            rows.append({"id": oid, "kind": o.kind, "text": o.text, "topics": topics[oid], "lectureTopics": lecture_topics[oid],
                         "questions": questions[oid], "finalTest": final[oid], "tasks": tasks[oid],
                         "attestationCriteria": criteria[oid], "means": means, "status": status, "problems": problems})
        worst = max((r["status"] for r in rows), key=lambda s: STATUS_ORDER[s], default="todo")
        comps.append({"id": c.id, "title": c.title, "standard": c.standard, "laborFunctions": c.labor_functions,
                      "laborFunctionNote": c.labor_function_note, "provenance": c.provenance, "status": worst, "outcomes": rows,
                      **_standard_view(c, candidates)})
    return {"competencies": comps,
            "summary": {"competencies": len(comps), "outcomes": sum(len(c["outcomes"]) for c in comps),
                        "outcomesWithTopic": with_topic, "outcomesWithEnoughMeans": enough}}


def competency_map_csv_rows(cmap: Dict[str, Any]) -> List[List[str]]:
    head = ["Компетенция", "Профстандарт", "Трудовые функции", "Результат", "Вид", "Темы", "Темы с лекциями", "Вопросы", "Задания",
            "Итоговый тест", "Критерии аттестации", "Средств", "Статус"]
    names = {"ok": "ок", "todo": "ещё не проверено", "error": "ошибка"}
    rows = [head]
    for c in cmap["competencies"]:
        lf = "; ".join(f"{d['code']} {d['title']}".strip() for d in c.get("laborFunctionDetails", [])) \
            or ", ".join(c["laborFunctions"]) or c["laborFunctionNote"] or "не подобрана"
        std = (f"{c['standard']} {c.get('standardTitle', '')}".strip() if c["standard"] else "")
        if std and c.get("laborFunctionsStatus") == "confirmed":
            std += " (подтверждён: " + ("из приложенного файла" if c["laborFunctionsSource"] == "reference" else "по справочнику") + ")"
        elif c["standard"]:
            std += " (не подтверждён)"
        for o in c["outcomes"]:
            rows.append([f"{c['id']}. {c['title']}", std, lf, f"{o['id']}. {o['text']}", KIND_NAMES.get(o["kind"], o["kind"]),
                         ", ".join(t["id"] for t in o["topics"]), ", ".join(o["lectureTopics"]), ", ".join(o["questions"]),
                         ", ".join(str(x) for x in o["tasks"]), ", ".join(o["finalTest"]),
                         ", ".join(str(n) for n in o["attestationCriteria"]), str(o["means"]), names[o["status"]]])
    return rows
