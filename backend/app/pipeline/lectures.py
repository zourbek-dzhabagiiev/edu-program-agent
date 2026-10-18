"""Шаг «Лекции»: по модулю план каждой лекции и слайды. Модель пишет содержание и доли времени этапов,
код считает минуты и число слайдов на тему, проверяет структуру и покрытие результатов."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.config import get_settings
from app.llm import PRO, LLMClient, parse_json
from app.models import Module, Request, Skeleton
from app.skills.loader import load_skill
from app.validators.lectures import check_lectures

from .assessment import _clean, _module_outcomes
from .comment import comment_block
from .retry import generate_validated
from .skeleton import apportion

MIN_SLIDES, MAX_SLIDES = 4, 12


def academic_hour_min() -> int:
    return get_settings().academic_hour_min


def slides_for(lecture_hours: float) -> int:
    return int(min(MAX_SLIDES, max(MIN_SLIDES, round(4 * lecture_hours))))


def lecture_topics(sk: Skeleton, module_id: str) -> List[Dict[str, Any]]:
    """Темы модуля с лекционными часами: минуты занятия и число слайдов считает код."""
    m = next((x for x in sk.modules if x.id == module_id), None)
    if m is None:
        return []
    known = {o.id for o in sk.outcomes}
    return [{"topicId": t.id, "title": t.title, "hours": t.hours.lec,
             "minutes": int(round(t.hours.lec * academic_hour_min())), "slides": slides_for(t.hours.lec),
             "outcomeIds": [o for o in t.outcome_ids if o in known]}
            for t in m.topics if t.hours.lec > 0]


def lectures_coverage(sk: Skeleton, results: Optional[List[Dict[str, Any]]]) -> Dict[str, List[str]]:
    """Какие модули с лекционными часами уже имеют планы лекций, а каких не хватает."""
    ready_ids = {r["moduleId"] for r in results or [] if r.get("lectures")}
    needed = [m.id for m in sk.modules if lecture_topics(sk, m.id)]
    return {"ready": [m for m in needed if m in ready_ids], "missing": [m for m in needed if m not in ready_ids]}


def _brief(sk: Skeleton, m: Module, request: Request, specs: List[Dict[str, Any]]) -> str:
    texts = {o.id: o for o in sk.outcomes}
    lines = [f"Программа: {request.topic}", f"Цель: {sk.goal}",
             f"Слушатели: {request.audience or 'не указано'}; входной уровень: {request.entry_level or 'не указано'}",
             f"Модуль: {m.title}", "Темы модуля, для которых нужны лекции:"]
    for s in specs:
        lines.append(f"- {s['topicId']}. {s['title']}: слайдов ровно {s['slides']}, лекция {s['minutes']} мин")
        for oid in s["outcomeIds"]:
            lines.append(f"    {oid} ({texts[oid].kind}): {texts[oid].text}")
    return "\n".join(lines)


def _finalize(data: Dict[str, Any], specs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_topic = {l.get("topicId"): l for l in data["lectures"]}
    out = []
    for s in specs:
        l = by_topic[s["topicId"]]
        plan = l["plan"]
        minutes = apportion(s["minutes"], [float(max(0, int(p.get("share") or 0))) for p in plan])
        out.append({
            "topicId": s["topicId"], "title": s["title"], "outcomeIds": s["outcomeIds"], "minutes": s["minutes"],
            "plan": [{"stage": _clean(p["stage"]).strip(), "share": p["share"], "minutes": mn, "content": _clean(p.get("content") or "").strip()}
                     for p, mn in zip(plan, minutes)],
            "slides": [{"kind": sl["kind"], "title": _clean(sl["title"]).strip(),
                        "bullets": [_clean(b).strip() for b in sl.get("bullets") or []],
                        "code": _clean(sl.get("code") or "").rstrip(), "notes": _clean(sl.get("notes") or "").strip(),
                        "outcomeIds": list(sl.get("outcomeIds") or [])} for sl in l["slides"]],
            "checkQuestions": [_clean(q).strip() for q in l.get("checkQuestions") or []],
            "provenance": "model",
        })
    return out


def _fix_code_slides(data: Dict[str, Any]) -> None:
    """Модель часто кладёт код на обычный слайд: средний слайд с кодом становится слайдом kind=code. Первый и последний не трогаем."""
    for l in data["lectures"]:
        slides = l.get("slides") if isinstance(l, dict) else None
        if not isinstance(slides, list):
            continue
        for sl in slides[1:-1]:
            if isinstance(sl, dict) and str(sl.get("code") or "").strip() and sl.get("kind") in ("content", "question"):
                sl["kind"] = "code"


def build_lectures(client: LLMClient, sk: Skeleton, request: Request, module_id: str, max_attempts: int = 3,
                   comment: str = "") -> Dict[str, Any]:
    m = next((x for x in sk.modules if x.id == module_id), None)
    if m is None:
        return {"moduleId": module_id, "lectures": [], "ok": False, "errors": ["Модуль не найден в каркасе"]}
    specs = lecture_topics(sk, module_id)
    if not specs:
        return {"moduleId": module_id, "lectures": [], "ok": False,
                "errors": ["В темах модуля нет лекционных часов, планы лекций не нужны"]}
    brief = _brief(sk, m, request, specs) + comment_block(comment)
    max_tokens = min(16000, 1500 + 280 * sum(s["slides"] for s in specs))
    state = {"text": ""}

    def generate(errors: List[str]) -> str:
        user = brief
        if errors:
            user += ("\n\nПрошлый ответ:\n" + state["text"]
                     + "\n\nПроверка нашла ошибки, исправь их и верни JSON целиком:\n- " + "\n- ".join(errors))
        reply = client.complete([{"role": "system", "content": load_skill("lectures").body}, {"role": "user", "content": user}],
                                step=f"lectures:{module_id}", model=PRO, max_tokens=max_tokens, temperature=0.3, json_mode=True)
        state["text"] = reply.text
        return reply.text

    def parse(text: str) -> Dict[str, Any]:
        data = parse_json(text)
        if not isinstance(data, dict) or not isinstance(data.get("lectures"), list):
            raise ValueError("ожидался объект с полем lectures")
        _fix_code_slides(data)
        return data

    def validate(data: Dict[str, Any]) -> List[str]:
        try:
            return check_lectures(data, specs)
        except (AttributeError, TypeError, ValueError) as e:
            return [f"неверная структура: {e!r}"]

    res = generate_validated(generate, parse, validate, max_attempts)
    if res.value is None:
        return {"moduleId": module_id, "lectures": [], "ok": False, "errors": res.errors or ["Модель не вернула разбираемый ответ"],
                "attempts": res.attempts}
    try:
        lectures = _finalize(res.value, specs)
    except (KeyError, TypeError, ValueError, AttributeError):
        return {"moduleId": module_id, "lectures": [], "ok": False, "errors": res.errors or ["Ответ модели нельзя собрать в планы лекций"],
                "attempts": res.attempts}
    return {"moduleId": module_id, "moduleTitle": m.title, "lectures": lectures, "ok": res.ok, "errors": res.errors, "attempts": res.attempts,
            "outcomeIds": _module_outcomes(m, {o.id for o in sk.outcomes})}
