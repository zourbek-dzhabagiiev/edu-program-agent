"""Шаг «Каркас»: модель предлагает структуру, веса тем и доли видов занятий, часы раскладывает код.
Итог всегда равен объёму; если проверка всё же не сошлась, код подправляет часы и помечает это."""
from __future__ import annotations

import math
from typing import List, Optional

from app.config import get_settings
from app.llm import LLMClient, TruncatedResponse, parse_json
from app.models import Request, Skeleton
from app.provenance import stamp_skeleton
from app.skills.loader import load_skill
from app.validators import Checks, check_for_request, error_messages

from .competencies import normalize_competencies
from .profstandards import candidates_block, stems, verify_competencies
from .retry import ValidatedResult, generate_validated


SHORTER = ("\n\nПрошлый ответ оборвался из-за длины. Отвечай короче: у каждой компетенции не больше четырёх "
           "laborFunctions, формулировки результатов и тем короткие, без пояснений вне JSON.")


def _n(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def _brief(request: Request) -> str:
    content = request.volume - attestation_hours_for(request, None)
    lines = [
        f"Тема: {request.topic}",
        f"Объём: {_n(request.volume)} ч вместе с аттестацией; содержательная часть без аттестации около {_n(content)} ч",
        f"Число тем: не больше {max(1, min(get_settings().max_topics, int(content // 2)))}",
        f"Слушатели: {request.audience or 'не указано'}",
        f"Входной уровень: {request.entry_level or 'не указано'}",
        f"Форма обучения: {request.form or 'не указано'}",
        f"Итоговая аттестация: {request.attestation or 'не указано, выбери подходящую'}",
    ]
    if request.required_topics:
        lines.append("Темы, названные в запросе (каждая обязательно получает свой модуль или отдельную тему): " + "; ".join(request.required_topics))
    if request.extra_requirements:
        lines.append("Пожелания и ограничения запроса (учти в темах и результатах): " + "; ".join(request.extra_requirements))
    if request.reference_topics:
        lines.append("Темы из материалов методиста (ориентир, формулировки не копируй, часы не переносим; бери только то, что соответствует запросу): "
                     + "; ".join(request.reference_topics))
    if request.self_study_only:
        lines.append("Вся работа самостоятельная, аудиторных занятий нет: часы всех тем идут в srs (split: srs 100)")
    if request.session_hours and request.sessions_per_week:
        weeks = request.duration_weeks or math.ceil(request.volume / (request.session_hours * request.sessions_per_week))
        lines.append(f"Занятия по {_n(request.session_hours)} ч, {request.sessions_per_week} раз в неделю, {weeks} недель: аудиторные часы "
                     f"(лекции, практики, лабораторные) вместе с аттестацией примерно {_n(request.session_hours * request.sessions_per_week * weeks)} ч, "
                     "остальное самостоятельная работа")
    if request.attestation_hours:
        lines.append(f"Итоговая аттестация занимает ровно {_n(request.attestation_hours)} ч")
    if request.min_practice_hours and not request.self_study_only:
        share = round(100 * request.min_practice_hours / request.volume)
        lines.append(f"Практика: практики и лабораторные вместе не меньше {share}% часов (в сумме pr и lab по темам)")
    block = candidates_block(request.profstandard_candidates)
    if block:
        lines.append(block)
    return "\n".join(lines)


def apportion(total: int, weights: List[float]) -> List[int]:
    """Делит целое число часов по весам без потерь (метод наибольших остатков)."""
    s = sum(weights)
    if total <= 0 or s <= 0:
        return [0] * len(weights)
    quotas = [total * w / s for w in weights]
    out = [int(q) for q in quotas]
    order = sorted(range(len(weights)), key=lambda i: quotas[i] - out[i], reverse=True)
    for i in order[: total - sum(out)]:
        out[i] += 1
    return out


def attestation_hours_for(request: Request, proposed) -> int:
    """Часы аттестации: названные в запросе имеют приоритет, иначе предложение модели в разумных пределах."""
    if request.attestation_hours:
        return max(1, int(round(request.attestation_hours)))
    return _clamp_attestation(proposed, request.volume)


def _clamp_attestation(hours, volume: float) -> int:
    top = max(2, round(volume * 0.1))
    try:
        return max(1, min(int(round(float(hours))), top))
    except (TypeError, ValueError):
        return 1


def allocate_hours(draft: dict, request: Request) -> Skeleton:
    """Черновик модели (веса и доли) -> каркас с целыми часами, сумма равна объёму, практика не меньше минимума."""
    att_hours = attestation_hours_for(request, (draft.get("attestation") or {}).get("hours"))
    topics = [t for m in draft["modules"] for t in m["topics"]]
    if not topics:
        raise ValueError("в каркасе нет тем")
    content = int(request.volume) - att_hours
    weights = [max(1.0, float(t.get("weight") or 1)) for t in topics]
    hours = apportion(content, weights)
    while 0 in hours and max(hours) > 1:
        hours[hours.index(max(hours))] -= 1
        hours[hours.index(0)] += 1

    data = {k: v for k, v in draft.items() if k != "modules"}
    data["attestation"] = {"form": (draft.get("attestation") or {}).get("form", ""), "hours": att_hours}
    data["modules"] = []
    i = 0
    for m in draft["modules"]:
        mod = {"id": m["id"], "title": m.get("title", ""), "topics": []}
        for t in m["topics"]:
            sp = t.get("split") or {}
            shares = [max(0.0, float(sp.get(k) or 0)) for k in ("lec", "pr", "lab", "srs")]
            if request.self_study_only:
                shares = [0, 0, 0, 1]
            elif sum(shares) == 0:
                shares = [1, 1, 0, 0]
            lec, pr, lab, srs = apportion(hours[i], shares)
            mod["topics"].append({"id": t["id"], "title": t.get("title", ""), "outcomeIds": t.get("outcomeIds", []),
                                  "hours": {"lec": lec, "pr": pr, "lab": lab, "srs": srs}})
            i += 1
        data["modules"].append(mod)
    sk = Skeleton.from_dict(data)

    need = 0 if request.self_study_only else (request.min_practice_hours or 0) - sum(t.hours.pr + t.hours.lab for m in sk.modules for t in m.topics)
    all_topics = [t for m in sk.modules for t in m.topics]
    while need > 0:
        donor = max(all_topics, key=lambda t: t.hours.lec + t.hours.srs)
        if donor.hours.lec + donor.hours.srs == 0:
            break
        if donor.hours.lec >= donor.hours.srs:
            donor.hours.lec -= 1
        else:
            donor.hours.srs -= 1
        donor.hours.pr += 1
        need -= 1
    _first_topic_gets_lecture(sk, request)
    sync_module_hours(sk)
    return sk


def _first_topic_gets_lecture(sk: Skeleton, request: Request) -> None:
    """Первая тема модуля включает лекцию: час берётся из СРС, а если её нет, из практики, пока минимум практики цел."""
    if request.self_study_only:
        return
    min_pr = request.min_practice_hours or 0
    practice = sum(t.hours.pr + t.hours.lab for m in sk.modules for t in m.topics)
    for m in sk.modules:
        if not m.topics:
            continue
        h = m.topics[0].hours
        if h.lec > 0 or h.total < 2:
            continue
        if h.srs >= 1:
            h.srs -= 1
        elif h.pr >= 1 and practice - 1 >= min_pr:
            h.pr -= 1
            practice -= 1
        elif h.lab >= 1 and practice - 1 >= min_pr:
            h.lab -= 1
            practice -= 1
        else:
            continue
        h.lec += 1


def sync_module_hours(sk: Skeleton) -> None:
    for m in sk.modules:
        m.planned_hours = sum(t.hours.total for t in m.topics)


def rebalance(sk: Skeleton, request: Request) -> List[str]:
    """Целыми часами доводит итог до запрошенного объёма. Возвращает пометки о сделанном."""
    notes: List[str] = []
    topics = [t for m in sk.modules for t in m.topics]
    if not topics:
        return notes
    if sk.attestation.hours <= 0:
        sk.attestation.hours = 1
        notes.append("У аттестации не было часов, программа поставила 1 ч. Проверьте.")
    min_pr = request.min_practice_hours or 0

    def practice() -> float:
        return sum(t.hours.pr + t.hours.lab for t in topics)

    def total() -> float:
        return sum(t.hours.total for t in topics) + sk.attestation.hours

    moved = 0
    guard = int(abs(total() - request.volume)) + 1
    while total() != request.volume and guard > 0:
        guard -= 1
        delta = request.volume - total()
        if delta < 0:
            fields = ["lec", "srs"] + (["pr", "lab"] if practice() - 1 >= min_pr else [])
            best = max(((getattr(t.hours, f), t, f) for t in topics for f in fields if getattr(t.hours, f) >= 1 and t.hours.total > 1), key=lambda x: x[0], default=None)
            if best is None:
                break
            setattr(best[1].hours, best[2], best[0] - 1)
            moved -= 1
        else:
            field_ = "pr" if practice() < min_pr else "lec"
            t = max(topics, key=lambda x: getattr(x.hours, field_))
            setattr(t.hours, field_, getattr(t.hours, field_) + 1)
            moved += 1
    sync_module_hours(sk)
    if moved:
        notes.append(f"Часы подправлены программой на {moved:+d} ч, чтобы итог сошёлся с запрошенным объёмом. Проверьте распределение.")
    return notes


def drop_unknown_outcomes(sk: Skeleton) -> List[str]:
    """Модель иногда пишет в тему идентификаторы компетенций («ПК-1») вместо результатов: убираем такие ссылки."""
    known = {o.id for o in sk.outcomes}
    notes: List[str] = []
    for m in sk.modules:
        for t in m.topics:
            bad = [oid for oid in t.outcome_ids if oid not in known]
            if bad:
                t.outcome_ids = [oid for oid in t.outcome_ids if oid in known]
                notes.append(f"В теме «{t.title}» убраны ссылки на несуществующие результаты ({', '.join(bad)}). "
                             "Проверьте, какие результаты она раскрывает.")
    return notes


def attach_uncovered(sk: Skeleton) -> List[str]:
    """Запасной ход, когда модель за все попытки не раскрыла результат: код привязывает его к теме с наибольшим
    совпадением слов (при равенстве к первой). Методисту сообщается, какую тему программа выбрала."""
    topics = [t for m in sk.modules for t in m.topics]
    if not topics:
        return []
    used = {oid for t in topics for oid in t.outcome_ids}
    notes: List[str] = []
    for o in sk.outcomes:
        if o.id in used:
            continue
        want = stems(o.text)
        best = max(topics, key=lambda t: len(want & stems(t.title)))
        best.outcome_ids.append(o.id)
        notes.append(f"Результат {o.id} не был раскрыт ни в одной теме, программа привязала его к теме «{best.title}». Проверьте.")
    return notes


def build_skeleton(client: LLMClient, request: Request, max_attempts: int = 3) -> ValidatedResult:
    """value: Skeleton (или None, если JSON не разобран); errors пусты при успехе; notes: что исправил код."""
    if not request.volume:
        raise ValueError("Объём в часах должен быть известен до построения каркаса")
    brief = _brief(request)
    state = {"text": "", "sk": None, "notes": []}

    def generate(errors: List[str]) -> str:
        user = brief
        if errors:
            user += (
                "\n\nПрошлый ответ:\n" + state["text"]
                + "\n\nПроверка нашла ошибки, исправь их и верни JSON целиком:\n- " + "\n- ".join(errors)
            )
        messages = [{"role": "system", "content": load_skill("skeleton").body}, {"role": "user", "content": user}]
        try:
            reply = client.complete(messages, step="skeleton", max_tokens=get_settings().max_tokens_skeleton, temperature=0.2, json_mode=True)
        except TruncatedResponse:
            messages[-1] = {"role": "user", "content": user + SHORTER}
            reply = client.complete(messages, step="skeleton", max_tokens=get_settings().max_tokens_skeleton, temperature=0.2, json_mode=True)
        state["text"] = reply.text
        return reply.text

    def parse(text: str) -> Skeleton:
        try:
            sk = allocate_hours(parse_json(text), request)
        except (KeyError, TypeError, AttributeError) as e:
            raise ValueError(f"неверная структура каркаса: {e!r}")
        state["notes"] = drop_unknown_outcomes(sk) + normalize_competencies(sk, request.template) + verify_competencies(sk, request)
        state["sk"] = sk
        return sk

    def validate(sk: Skeleton) -> List[str]:
        return error_messages(check_for_request(sk, request))

    res = generate_validated(generate, parse, validate, max_attempts)
    if not res.ok and res.value is not None:
        res.notes = attach_uncovered(res.value) + rebalance(res.value, request)
        res.errors = validate(res.value)
    if res.value is not None:
        res.notes = list(res.notes) + state["notes"]
    if res.value is not None:
        stamp_skeleton(res.value, request)
    return res


def final_checks(sk: Skeleton, request: Request) -> Checks:
    return check_for_request(sk, request)
