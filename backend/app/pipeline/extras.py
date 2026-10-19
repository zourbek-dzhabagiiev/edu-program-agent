"""Части комплекта, которые строит код без модели: итоговый тест заданного размера, календарная последовательность,
статус пожеланий запроса. Модель ничего не добавляет, всё берётся из утверждённого каркаса и прошедших проверку вопросов."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional

from app.models import Request, Skeleton
from app.pipeline.skeleton import apportion

TEST_SIZE = re.compile(r"(\d+)\s*(?:тестов\w*\s+)?вопрос", re.IGNORECASE)
DIFFICULTY_RANK = {"medium": 0, "advanced": 1, "basic": 2}


def final_test_size(request: Request) -> Optional[int]:
    """Размер итогового теста из пожеланий запроса («итоговый тест на 10 вопросов»), если он назван."""
    for text in request.extra_requirements + [request.attestation]:
        low = (text or "").lower()
        if "тест" in low:
            m = TEST_SIZE.search(low)
            if m and 1 <= int(m.group(1)) <= 200:
                return int(m.group(1))
    return None


def build_final_test(modules: List[Dict[str, Any]], size: int, outcome_ids: List[str]) -> Dict[str, Any]:
    """Берёт вопросы по кругу по результатам, чтобы тест раскрывал все результаты. Вопросы с сомнением в ключе не берутся."""
    pools: Dict[str, List[Dict[str, Any]]] = {o: [] for o in outcome_ids}
    for m in modules:
        for q in m["questions"]:
            if not q.get("review") and q["outcomeId"] in pools:
                pools[q["outcomeId"]].append(q)
    for pool in pools.values():
        pool.sort(key=lambda q: DIFFICULTY_RANK.get(q["difficulty"], 3))
    chosen: List[str] = []
    while len(chosen) < size and any(pools.values()):
        for o in outcome_ids:
            if pools[o] and len(chosen) < size:
                chosen.append(pools[o].pop(0)["id"])
    return {"requested": size, "size": len(chosen), "shortage": size - len(chosen), "questionIds": chosen}


def final_test_questions(kit: Dict[str, Any]) -> List[Dict[str, Any]]:
    ft = kit.get("finalTest")
    if not ft:
        return []
    by_id = {q["id"]: q for m in kit.get("modules", []) for q in m["questions"]}
    return [by_id[i] for i in ft["questionIds"] if i in by_id]


def requirement_status(request: Request, kit: Optional[Dict[str, Any]], lectures: Optional[Dict[str, Any]] = None,
                       sk: Optional[Skeleton] = None) -> List[Dict[str, str]]:
    """Что с каждым пожеланием запроса: сделано, не сделано или учтено только в каркасе."""
    out: List[Dict[str, str]] = []
    for text in request.extra_requirements:
        low = text.lower()
        if "тест" in low and TEST_SIZE.search(low):
            ft = (kit or {}).get("finalTest")
            if ft and ft["shortage"] == 0:
                status, note = "done", f"Итоговый тест из {ft['size']} вопросов собран из проверенных вопросов комплекта."
            elif ft:
                status, note = "partial", f"Собрано {ft['size']} из {ft['requested']} вопросов: прошедших проверку не хватило."
            else:
                status, note = "todo", "Итоговый тест собирается после создания комплекта."
        elif re.search(r"слайд|презентац", low):
            ready, missing = (lectures or {}).get("ready", []), (lectures or {}).get("missing", [])
            if ready and not missing:
                status, note = "done", "Слайды и планы лекций созданы для всех модулей с лекциями."
            elif ready:
                status, note = "partial", "Слайды созданы для модулей: " + ", ".join(ready) + ". Остальные создаются кнопкой на экране комплекта."
            else:
                status, note = "todo", "Слайды создаются вместе с комплектом, для остальных модулей по кнопке."
        elif re.search(r"литератур|источник", low):
            lit = (kit or {}).get("literature") or {}
            if lit.get("web") or lit.get("books"):
                status, note = "done", "Литература подобрана: ссылки проверены на открытие, книги помечены «не подтверждён»."
            else:
                status, note = "todo", "Литература подбирается вместе с комплектом."
        elif sk is not None and re.search(r"недел|срок", low) and request.has_schedule:
            plan = calendar_plan(sk, request)
            status, note = ("done", f"График построен и укладывается в срок: {len(plan['weeks'])} нед.") if plan["fits"] else ("not_done", plan["note"])
        else:
            status, note = "manual", "Учтено при составлении каркаса и результатов. Проверьте вручную."
        out.append({"text": text, "status": status, "note": note})
    return out


def calendar_rows(sk: Skeleton) -> List[Dict[str, Any]]:
    """Последовательность изучения с нарастающим итогом. Недели и даты задаёт методист: в запросе их, как правило, нет."""
    rows: List[Dict[str, Any]] = []
    total = 0.0
    for m in sk.modules:
        for t in m.topics:
            total += t.hours.total
            rows.append({"module": m.title, "topic": t.title, "hours": t.hours.total, "cumulative": total})
    if sk.attestation.hours:
        total += sk.attestation.hours
        rows.append({"module": "Итоговая аттестация", "topic": sk.attestation.form, "hours": sk.attestation.hours, "cumulative": total})
    return rows


def _fill(items: List[Dict[str, Any]], capacity) -> List[Dict[str, Any]]:
    """Нарезает аудиторные часы по порядку на ячейки (занятия или недели): capacity(i) даёт вместимость ячейки i.
    Самостоятельная работа темы записывается в ячейку, где тема началась."""
    cells: List[Dict[str, Any]] = []
    free = 0.0
    for it in items:
        left, started = it["hours"], False
        while left > 1e-9:
            if free <= 1e-9:
                free = capacity(len(cells))
                cells.append({"hours": 0.0, "srs": 0.0, "topics": []})
            take = min(left, free)
            cell = cells[-1]
            cell["hours"] += take
            if it["title"] not in cell["topics"]:
                cell["topics"].append(it["title"])
            if not started:
                cell["srs"] += it["srs"]
                started = True
            left -= take
            free -= take
        if not started and it["srs"]:
            if not cells:
                cells.append({"hours": 0.0, "srs": 0.0, "topics": []})
            cells[-1]["srs"] += it["srs"]
            if it["title"] not in cells[-1]["topics"]:
                cells[-1]["topics"].append(it["title"])
    return cells


def calendar_plan(sk: Skeleton, req: Request) -> Dict[str, Any]:
    """График по числам запроса: занятия и недели. Числа берутся только из запроса; даты не ставятся.
    mode: sessions (есть часы и частота занятий), weeks (только срок), sequence (чисел нет)."""
    items = [{"title": t.title, "hours": t.hours.lec + t.hours.pr + t.hours.lab, "srs": t.hours.srs}
             for m in sk.modules for t in m.topics]
    if sk.attestation.hours:
        items.append({"title": "Итоговая аттестация", "hours": float(sk.attestation.hours), "srs": 0.0})
    audit = sum(i["hours"] for i in items)
    h, n, w = req.session_hours, req.sessions_per_week, req.duration_weeks
    if h and n and audit > 0:
        sessions = _fill(items, lambda i: h)
        sessions = [{"n": i + 1, "week": i // n + 1, **c} for i, c in enumerate(sessions)]
        weeks = _weeks(sessions)
        fits = w is None or len(weeks) <= w
        note = "" if fits else f"График не укладывается в {w} недель: нужно {len(weeks)}. Измените часы занятий или срок."
        return {"mode": "sessions", "sessions": sessions, "weeks": weeks, "fits": fits, "note": note}
    if w and audit > 0:
        total = int(round(audit))
        caps = apportion(total, [1] * w)
        caps[-1] += audit - total
        cells = _fill(items, lambda i: float(caps[i]) if i < w else audit)
        weeks = [{"week": i + 1, "hours": c["hours"], "srs": c["srs"], "topics": c["topics"]} for i, c in enumerate(cells)]
        return {"mode": "weeks", "sessions": [], "weeks": weeks, "fits": len(weeks) <= w, "note": ""}
    return {"mode": "sequence", "sessions": [], "weeks": [], "fits": True, "note": ""}


def _weeks(sessions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for s in sessions:
        if not out or out[-1]["week"] != s["week"]:
            out.append({"week": s["week"], "hours": 0.0, "srs": 0.0, "topics": []})
        o = out[-1]
        o["hours"] += s["hours"]
        o["srs"] += s["srs"]
        o["topics"] += [t for t in s["topics"] if t not in o["topics"]]
    return out
