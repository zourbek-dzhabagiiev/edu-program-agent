"""Шаг «Рабочие программы модулей»: программа модуля собирается кодом из каркаса, оценочных материалов и планов лекций.
Модель пишет только краткое содержание каждой темы, один вызов на модуль."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional

from app.config import get_settings
from app.llm import PRO, LLMClient, LLMError, StepStopped, parse_json
from app.logs import log
from app.models import Module, Request, Skeleton
from app.skills.loader import load_skill
from app.validators.workprogram import check_summaries

from .assessment import _clean, _module_outcomes
from .retry import generate_validated


def _brief(sk: Skeleton, m: Module, request: Request) -> str:
    texts = {o.id: o for o in sk.outcomes}
    lines = [f"Программа: {request.topic}", f"Слушатели: {request.audience or 'не указано'}; входной уровень: {request.entry_level or 'не указано'}",
             f"Модуль: {m.title}", "Темы модуля:"]
    for t in m.topics:
        h = t.hours
        lines.append(f"- {t.id}. {t.title} (лекции {h.lec:g} ч, практики {h.pr:g} ч, лабораторные {h.lab:g} ч, самостоятельная работа {h.srs:g} ч)")
        for oid in t.outcome_ids:
            if oid in texts:
                lines.append(f"    {oid} ({texts[oid].kind}): {texts[oid].text}")
    return "\n".join(lines)


def _summaries(client: LLMClient, sk: Skeleton, m: Module, request: Request, max_attempts: int = 3) -> Dict[str, Any]:
    ids = [t.id for t in m.topics]
    brief = _brief(sk, m, request)
    state = {"text": ""}

    def generate(errors: List[str]) -> str:
        user = brief
        if errors:
            user += "\n\nПрошлый ответ:\n" + state["text"] + "\n\nИсправь ошибки и верни JSON целиком:\n- " + "\n- ".join(errors)
        reply = client.complete([{"role": "system", "content": load_skill("workprogram").body}, {"role": "user", "content": user}],
                                step=f"workprogram:{m.id}", model=PRO, max_tokens=min(4000, 600 + 250 * len(ids)), temperature=0.3, json_mode=True)
        state["text"] = reply.text
        return reply.text

    def parse(text: str) -> Dict[str, Any]:
        data = parse_json(text)
        if not isinstance(data, dict) or not isinstance(data.get("topics"), list):
            raise ValueError("ожидался объект с полем topics")
        return data

    return generate_validated(generate, parse, lambda d: check_summaries(d, ids), max_attempts)


def assemble_module(sk: Skeleton, m: Module, summaries: Dict[str, str], kit_module: Optional[Dict[str, Any]],
                    lectures: Optional[Dict[str, Any]], errors: List[str]) -> Dict[str, Any]:
    """Всё, кроме кратких содержаний, берётся из готовых данных: цели, часы, оценочные средства, план лекций."""
    known = {o.id: o for o in sk.outcomes}
    oids = _module_outcomes(m, set(known))
    plans = {l["topicId"]: l for l in (lectures or {}).get("lectures", [])}
    hours = {k: sum(getattr(t.hours, k) for t in m.topics) for k in ("lec", "pr", "lab", "srs")}
    hours["total"] = sum(hours.values())
    tasks = (kit_module or {}).get("tasks", [])
    return {
        "moduleId": m.id, "title": m.title,
        "goal": "Сформировать у слушателей результаты обучения: " + ", ".join(oids) + "." if oids else "",
        "outcomes": [{"id": o, "kind": known[o].kind, "text": known[o].text} for o in oids],
        "hours": hours,
        "topics": [{"topicId": t.id, "title": t.title, "hours": t.hours.to_dict(), "outcomeIds": list(t.outcome_ids),
                    "summary": summaries.get(t.id, ""),
                    "lecturePlan": [{"stage": p["stage"], "minutes": p["minutes"]} for p in plans[t.id]["plan"]] if t.id in plans else []}
                   for t in m.topics],
        "assessment": {"questions": len((kit_module or {}).get("questions", [])),
                       "tasks": [{"id": x["id"], "title": x["title"]} for x in tasks]},
        "errors": errors, "provenance": "model",
    }


def refresh_workprogram(wp: Optional[Dict[str, Any]], module_id: str, kit_module: Optional[Dict[str, Any]],
                        lectures: Optional[Dict[str, Any]] = None) -> None:
    """После точечной правки обновляет в рабочей программе копии оценочных средств и планов лекций."""
    mod = next((x for x in (wp or {}).get("modules", []) if x.get("moduleId") == module_id), None)
    if mod is None:
        return
    if kit_module is not None:
        mod["assessment"] = {"questions": len(kit_module.get("questions", [])),
                             "tasks": [{"id": x["id"], "title": x["title"]} for x in kit_module.get("tasks", [])]}
    if lectures is not None:
        plans = {l["topicId"]: l for l in lectures.get("lectures", [])}
        for t in mod.get("topics", []):
            t["lecturePlan"] = [{"stage": p["stage"], "minutes": p["minutes"]} for p in plans[t["topicId"]]["plan"]] if t["topicId"] in plans else []


def build_workprograms(client: LLMClient, sk: Skeleton, request: Request, kit: Optional[Dict[str, Any]],
                       lectures: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    kit_modules = {x["moduleId"]: x for x in (kit or {}).get("modules", [])}
    lecture_by_module = {r["moduleId"]: r for r in lectures or [] if r.get("lectures")}

    def one(m: Module) -> Dict[str, Any]:
        try:
            res = _summaries(client, sk, m, request)
        except StepStopped:
            raise
        except LLMError as e:
            log.warning("Содержание тем модуля %s не создано: %s", m.id, type(e).__name__)
            return assemble_module(sk, m, {}, kit_modules.get(m.id), lecture_by_module.get(m.id),
                                   ["Содержание тем не создано: сервис генерации не ответил. Переделайте рабочие программы."])
        summaries: Dict[str, str] = {}
        if res.value is not None:
            for t in res.value["topics"]:
                if isinstance(t, dict) and t.get("topicId") and t.get("summary"):
                    summaries[t["topicId"]] = _clean(str(t["summary"])).strip()
        return assemble_module(sk, m, summaries, kit_modules.get(m.id), lecture_by_module.get(m.id),
                               res.errors or ([] if res.value is not None else ["Модель не вернула разбираемый ответ"]))

    workers = get_settings().assessment_workers
    if workers == 1 or len(sk.modules) <= 1:
        modules = [one(m) for m in sk.modules]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            modules = list(pool.map(one, sk.modules))
    return {"modules": modules, "ok": all(not m["errors"] for m in modules)}
