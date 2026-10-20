"""Шаг «Аннотация и оборудование»: модель пишет аннотацию и предлагает перечень программного обеспечения, код проверяет."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from app.config import get_settings
from app.llm import PRO, LLMClient, parse_json
from app.models import Request, Skeleton
from app.skills.loader import load_skill
from app.validators.context import MAX_SOFTWARE, check_context

from .assessment import _clean
from .retry import generate_validated


# Утверждения, которые агент проверить не может: язык интерфейса, доступность, цена, лицензия
UNVERIFIABLE = re.compile(r"русск\w*|интерфейс\w*\s+на|доступн\w*|в\s+росси|бесплатн\w*|лиценз\w*|официальн\w+\s+сайт|отечественн\w*",
                          re.IGNORECASE)


def _plain_purpose(text: str) -> str:
    """Из назначения убираются части с непроверяемыми утверждениями, остальное сохраняется как было."""
    kept = []
    for part in text.split(";"):
        pieces = [p.strip() for p in part.split(",") if p.strip() and not UNVERIFIABLE.search(p)]
        if pieces:
            kept.append(", ".join(pieces))
    return "; ".join(kept).strip(" .")


def _brief(sk: Skeleton, request: Request) -> str:
    lines = [f"Программа: {request.topic}", f"Цель: {sk.goal}",
             f"Слушатели: {request.audience or 'не указано'}; входной уровень: {request.entry_level or 'не указано'}",
             f"Объём: {request.volume:g} ч; форма: {request.form or 'не указана'}" if request.volume else f"Форма: {request.form or 'не указана'}",
             "Модули: " + "; ".join(m.title for m in sk.modules)]
    if request.extra_requirements:
        lines.append("Пожелания запроса: " + "; ".join(request.extra_requirements))
    return "\n".join(lines)


def build_context(client: LLMClient, sk: Skeleton, request: Request, max_attempts: int = 2) -> Optional[Dict[str, Any]]:
    """None, если за две попытки ответ не прошёл проверку: раздел тогда остаётся для методиста."""
    brief = _brief(sk, request)
    state = {"text": ""}

    def generate(errors: List[str]) -> str:
        user = brief
        if errors:
            user += "\n\nПрошлый ответ:\n" + state["text"] + "\n\nИсправь ошибки и верни JSON целиком:\n- " + "\n- ".join(errors)
        reply = client.complete([{"role": "system", "content": load_skill("context").body}, {"role": "user", "content": user}],
                                step="context", model=PRO, max_tokens=get_settings().max_tokens_context, temperature=0.3, json_mode=True)
        state["text"] = reply.text
        return reply.text

    def parse(text: str) -> Dict[str, Any]:
        data = parse_json(text)
        if not isinstance(data, dict):
            raise ValueError("ожидался объект с полями annotation и software")
        return data

    res = generate_validated(generate, parse, check_context, max_attempts)
    if res.value is None or res.errors:
        return None
    data = res.value
    software = [{"name": _clean(str(s["name"])).strip(), "purpose": _plain_purpose(_clean(str(s["purpose"])))}
                for s in data["software"]][:MAX_SOFTWARE]
    software = [s for s in software if s["purpose"]]
    return {"annotation": _clean(str(data["annotation"])).strip(), "software": software, "provenance": "model"}
