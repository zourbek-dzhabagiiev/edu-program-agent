"""Части комплекта, которые строит код без модели: итоговый тест заданного размера, календарная последовательность,
статус пожеланий запроса. Модель ничего не добавляет, всё берётся из утверждённого каркаса и прошедших проверку вопросов."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from app.models import Request, Skeleton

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


def requirement_status(request: Request, kit: Optional[Dict[str, Any]], lectures: Optional[Dict[str, Any]] = None) -> List[Dict[str, str]]:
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
