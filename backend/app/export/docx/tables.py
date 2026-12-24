"""Общие помощники документа: таблицы, пометки «не сформировано», строки учебного плана и карты компетенций."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.models import Request, Skeleton
from app.normative import CONFIRMED, competency_standard
from app.templates.registry import get_template
from app.validators.competency_map import build_competency_map

from .style import MUTED, style_table

EMPTY = "____________"
PENDING = "[Не сформировано агентом: заполняется методистом или на следующем шаге]"
UNCONFIRMED = "не подтверждён"


def num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def table(doc, header: List[str], rows: List[List[str]]) -> None:
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    for i, h in enumerate(header):
        t.rows[0].cells[i].text = h
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = v
    style_table(t, [header, *rows])


def pending(doc, note: str = PENDING) -> None:
    p = doc.add_paragraph()
    r = p.add_run(note)
    r.italic = True
    r.font.color.rgb = MUTED


def plan_rows(sk: Skeleton, detailed: bool) -> List[List[str]]:
    rows: List[List[str]] = []
    for m in sk.modules:
        h = [sum(getattr(t.hours, k) for t in m.topics) for k in ("lec", "pr", "lab", "srs")]
        rows.append([m.title, num(sum(h)), *[num(x) for x in h], ""])
        if detailed:
            for t in m.topics:
                th = t.hours
                rows.append([f"    {t.title}", num(th.total), num(th.lec), num(th.pr), num(th.lab), num(th.srs), ""])
    a = sk.attestation
    rows.append([f"Итоговая аттестация: {a.form}", num(a.hours), "0", "0", "0", "0", a.form])
    total = sum(t.hours.total for m in sk.modules for t in m.topics) + a.hours
    parts = [sum(getattr(t.hours, k) for m in sk.modules for t in m.topics) for k in ("lec", "pr", "lab", "srs")]
    rows.append(["Итого", num(total), *[num(x) for x in parts], ""])
    return rows


def function_cell(c, req: Request) -> str:
    """Профстандарт и трудовые функции компетенции с пометкой, откуда они взяты."""
    std = competency_standard(c, req)
    if std:
        cand = std["candidate"]
        status = "подтверждён" if std["status"] == CONFIRMED else UNCONFIRMED
        return (f"{cand['code']} «{cand['title']}»\nТрудовые функции: " + "; ".join(std["functions"]) + f"\n({status}: {std['note']})")
    if c.labor_function_note:
        return f"{c.labor_function_note} ({UNCONFIRMED})"
    return f"{EMPTY} (подходящая трудовая функция не найдена, указывает методист, {UNCONFIRMED})"


def competency_table(doc, sk: Skeleton, template: str, req: Request) -> None:
    with_function = bool(get_template(template).get("requiresProfStandards"))
    header = ["Компетенция"] + (["Трудовая функция (код)"] if with_function else []) + ["Знания", "Умения", "Навыки"]
    kinds = {o.id: o for o in sk.outcomes}
    rows = []
    for c in sk.competencies:
        row = [f"{c.id}. {c.title}"]
        if with_function:
            row.append(function_cell(c, req))
        for kind in ("knowledge", "ability", "skill"):
            row.append("\n".join(f"{oid}. {kinds[oid].text}" for oid in c.outcome_ids if oid in kinds and kinds[oid].kind == kind))
        rows.append(row)
    table(doc, header, rows)


def map_table(doc, sk: Skeleton, kit: Dict[str, Any], lectures: Optional[List[Dict[str, Any]]],
              candidates: Optional[List[Dict[str, Any]]] = None) -> None:
    cmap = build_competency_map(sk, kit, lectures, candidates)
    rows = []
    for c in cmap["competencies"]:
        rows.append([f"{c['id']}. {c['title']}", "", "", "", ""])
        for o in c["outcomes"]:
            rows.append([f"{o['id']}. {o['text']}", ", ".join(t["id"] for t in o["topics"]), ", ".join(o["questions"]),
                         ", ".join(str(x) for x in o["tasks"]),
                         "да" if o["status"] == "ok" else "НЕТ: " + "; ".join(o["problems"])])
    table(doc, ["Компетенция / результат", "Темы", "Вопросы", "Задания", "Итог"], rows)


def coverage_table(doc, sk: Skeleton, kit: Dict[str, Any]) -> None:
    q_count: Dict[str, int] = {}
    t_count: Dict[str, int] = {}
    for m in kit.get("modules", []):
        for q in m.get("questions", []):
            q_count[q["outcomeId"]] = q_count.get(q["outcomeId"], 0) + 1
        for t in m.get("tasks", []):
            for o in t.get("outcomeIds", []):
                t_count[o] = t_count.get(o, 0) + 1
    rows = []
    for o in sk.outcomes:
        q, t = q_count.get(o.id, 0), t_count.get(o.id, 0)
        rows.append([o.id, o.text, str(q), str(t), "да" if q + t >= 2 else "НЕТ: меньше двух средств"])
    table(doc, ["Результат", "Формулировка", "Вопросов", "Заданий", "Проверяется двумя средствами"], rows)
