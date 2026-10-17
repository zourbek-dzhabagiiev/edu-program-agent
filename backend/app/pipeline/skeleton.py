"""Шаг «Каркас»: модель предлагает, код проверяет часы и покрытие, ошибки возвращаются модели."""
from __future__ import annotations

from pathlib import Path
from typing import List

from app.llm import LLMClient, parse_json
from app.models import Request, Skeleton
from app.validators import Checks, check_skeleton, error_messages

from .retry import ValidatedResult, generate_validated

PROMPT = (Path(__file__).parent / "prompts" / "skeleton.md").read_text(encoding="utf-8")


def _brief(request: Request) -> str:
    lines = [
        f"Тема: {request.topic}",
        f"Объём: {request.volume:g} ч (вместе с аттестацией)",
        f"Слушатели: {request.audience or 'не указано'}",
        f"Входной уровень: {request.entry_level or 'не указано'}",
        f"Форма обучения: {request.form or 'не указано'}",
        f"Итоговая аттестация: {request.attestation or 'не указано, выбери подходящую'}",
    ]
    if request.min_practice_hours:
        lines.append(f"Ограничение: практики и лабораторные не меньше {request.min_practice_hours:g} ч")
    return "\n".join(lines)


def build_skeleton(client: LLMClient, request: Request, max_attempts: int = 3) -> ValidatedResult:
    """Возвращает ValidatedResult: value это Skeleton (или None, если JSON не разобран), errors пусты при успехе."""
    if not request.volume:
        raise ValueError("Объём в часах должен быть известен до построения каркаса")
    brief = _brief(request)
    last = {"text": ""}

    def generate(errors: List[str]) -> str:
        user = brief
        if errors:
            user += (
                "\n\nПрошлый ответ:\n" + last["text"]
                + "\n\nВ нём ошибки, исправь их и верни JSON целиком:\n- " + "\n- ".join(errors)
            )
        reply = client.complete(
            [{"role": "system", "content": PROMPT}, {"role": "user", "content": user}],
            step="skeleton",
            max_tokens=6000,
            temperature=0.2,
            json_mode=True,
        )
        last["text"] = reply.text
        return reply.text

    def parse(text: str) -> Skeleton:
        try:
            return Skeleton.from_dict(parse_json(text))
        except (KeyError, TypeError, AttributeError) as e:
            raise ValueError(f"неверная структура каркаса: {e!r}")

    def validate(sk: Skeleton) -> List[str]:
        return error_messages(check_skeleton(sk, request.volume, request.min_practice_hours))

    return generate_validated(generate, parse, validate, max_attempts)


def final_checks(sk: Skeleton, request: Request) -> Checks:
    return check_skeleton(sk, request.volume, request.min_practice_hours)
