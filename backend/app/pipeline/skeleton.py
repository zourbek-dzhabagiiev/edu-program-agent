"""Шаг «Каркас»: модель предлагает темы и часы, арифметику ведёт код.
Часы модулей считаются суммой тем; если за попытки итог не сошёлся, код подправляет часы сам и помечает это."""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from app.llm import LLMClient, parse_json
from app.models import Request, Skeleton
from app.validators import Checks, check_skeleton, error_messages

from .retry import ValidatedResult, generate_validated

PROMPT = (Path(__file__).parent / "prompts" / "skeleton.md").read_text(encoding="utf-8")


def _n(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def _brief(request: Request) -> str:
    lines = [
        f"Тема: {request.topic}",
        f"Объём: {_n(request.volume)} ч (вместе с аттестацией)",
        f"Слушатели: {request.audience or 'не указано'}",
        f"Входной уровень: {request.entry_level or 'не указано'}",
        f"Форма обучения: {request.form or 'не указано'}",
        f"Итоговая аттестация: {request.attestation or 'не указано, выбери подходящую'}",
    ]
    if request.min_practice_hours:
        lines.append(f"Ограничение: практики и лабораторные не меньше {_n(request.min_practice_hours)} ч")
    return "\n".join(lines)


def sync_module_hours(sk: Skeleton) -> None:
    for m in sk.modules:
        m.planned_hours = sum(t.hours.total for t in m.topics)


def hours_table(sk: Skeleton, request: Request) -> str:
    """Расчёт кодом для подсказки модели: где сколько часов и на сколько промах."""
    rows = [f"- {m.title}: {_n(m.planned_hours)} ч" for m in sk.modules]
    rows.append(f"- Аттестация: {_n(sk.attestation.hours)} ч")
    c = check_skeleton(sk, request.volume, request.min_practice_hours)
    diff = c.sum - request.volume
    if diff:
        verb = "убери" if diff > 0 else "добавь"
        rows.append(f"Итого {_n(c.sum)} ч, нужно {_n(request.volume)} ч: {verb} {_n(abs(diff))} ч.")
    if request.min_practice_hours and c.practice < request.min_practice_hours:
        rows.append(f"Практики и лабораторные: {_n(c.practice)} ч, нужно не меньше {_n(request.min_practice_hours)} ч.")
    return "\n".join(rows)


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


def build_skeleton(client: LLMClient, request: Request, max_attempts: int = 3) -> ValidatedResult:
    """value: Skeleton (или None, если JSON не разобран); errors пусты при успехе; notes: что исправил код."""
    if not request.volume:
        raise ValueError("Объём в часах должен быть известен до построения каркаса")
    brief = _brief(request)
    state = {"text": "", "sk": None}

    def generate(errors: List[str]) -> str:
        user = brief
        if errors:
            table = hours_table(state["sk"], request) if state["sk"] else ""
            user += (
                "\n\nПрошлый ответ:\n" + state["text"]
                + "\n\nПроверка нашла ошибки, исправь их и верни JSON целиком:\n- " + "\n- ".join(errors)
                + ("\n\nРасчёт программы по прошлому ответу:\n" + table if table else "")
            )
        reply = client.complete(
            [{"role": "system", "content": PROMPT}, {"role": "user", "content": user}],
            step="skeleton",
            max_tokens=6000,
            temperature=0.2,
            json_mode=True,
        )
        state["text"] = reply.text
        return reply.text

    def parse(text: str) -> Skeleton:
        try:
            sk = Skeleton.from_dict(parse_json(text))
        except (KeyError, TypeError, AttributeError) as e:
            raise ValueError(f"неверная структура каркаса: {e!r}")
        sync_module_hours(sk)
        state["sk"] = sk
        return sk

    def validate(sk: Skeleton) -> List[str]:
        return error_messages(check_skeleton(sk, request.volume, request.min_practice_hours))

    res = generate_validated(generate, parse, validate, max_attempts)
    if not res.ok and res.value is not None:
        res.notes = rebalance(res.value, request)
        res.errors = validate(res.value)
    return res


def final_checks(sk: Skeleton, request: Request) -> Checks:
    return check_skeleton(sk, request.volume, request.min_practice_hours)
