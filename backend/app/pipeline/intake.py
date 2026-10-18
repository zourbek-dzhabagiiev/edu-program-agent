"""Шаги «Приём» и «Уточнения»: модель разбирает запрос, шаблон и вопросы определяет код."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.ingest import Reference, digest, topic_titles
from app.llm import LLMClient, parse_json
from app.models import Request

PROMPT = (Path(__file__).parent / "prompts" / "intake.md").read_text(encoding="utf-8")

PROFESSIONAL = ("повышение квалификации", "повышения квалификации", "стажировк", "профстандарт", "профессиональный стандарт", "удостоверение")
GENERAL = ("общеразвивающ", "школьник", "кружок", "интенсив")

QUESTIONS: Dict[str, Dict[str, object]] = {
    "template": {
        "label": "Какая это программа: повышение квалификации или общеразвивающая?",
        "hint": "От этого зависит шаблон документа. Для повышения квалификации нужны профстандарты и выдаётся удостоверение.",
        "placeholder": "Например, повышение квалификации",
    },
    "volume": {
        "label": "Сколько часов должна занимать программа?",
        "hint": "Итог вместе с аттестацией сойдётся ровно с этим числом. От 16 до 500 часов.",
        "placeholder": "Например, 72",
    },
    "entryLevel": {
        "label": "Что слушатели уже умеют по теме программы?",
        "hint": "От этого зависит, с каких тем начинать.",
        "placeholder": "Например, знают основы сетей и Linux",
    },
    "attestation": {
        "label": "Как проверить результат в конце программы?",
        "hint": "Например, тест, зачёт, защита проекта или экзамен с практическим заданием.",
        "placeholder": "Например, защита проекта",
    },
    "form": {
        "label": "В какой форме проходит обучение?",
        "hint": "Очно, заочно или очно-заочно с дистанционными технологиями.",
        "placeholder": "Например, очно",
    },
    "audience": {
        "label": "Для кого эта программа?",
        "hint": "Профессия, возраст или класс слушателей.",
        "placeholder": "Например, учителя школ",
    },
}
MAX_QUESTIONS = 5


def select_template(text: str, kind_hint: Optional[str]) -> Tuple[Optional[str], str]:
    """Шаблон выбирает код по признакам в запросе. Если признаки спорят или их нет, берётся подсказка модели; без неё шаблон не выбран."""
    low = text.lower()
    pro = [w for w in PROFESSIONAL if w in low]
    gen = [w for w in GENERAL if w in low]
    if pro and not gen:
        return "dpp_pk", f"В запросе сказано: «{pro[0]}»."
    if gen and not pro:
        return "dop", f"В запросе сказано: «{gen[0]}»."
    if kind_hint == "professional":
        return "dpp_pk", "По смыслу запроса это программа профессиональной подготовки."
    if kind_hint == "general":
        return "dop", "По смыслу запроса это общеразвивающая программа."
    return None, ""


def _text(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None


def _texts(v, limit: int = 12) -> List[str]:
    return [x.strip() for x in v if isinstance(x, str) and x.strip()][:limit] if isinstance(v, list) else []


REFERENCE_FIELDS = ("volume", "audience", "entryLevel", "form", "attestation")


def _shown_only_in_files(value, request_text: str) -> bool:
    if isinstance(value, float):
        return str(int(value)) not in re.findall(r"\d+", request_text)
    return str(value).lower() not in request_text


def parse_request(client: LLMClient, text: str, references: Optional[List[Reference]] = None) -> Request:
    summary = digest(references or [])
    user = text if not summary else f"{text}\n\nМатериалы методиста (выжимка):\n{summary}"
    reply = client.complete(
        [{"role": "system", "content": PROMPT}, {"role": "user", "content": user}],
        step="intake",
        max_tokens=600,
        temperature=0,
        json_mode=True,
    )
    data = parse_json(reply.text)
    template, reason = select_template(text, data.get("kindHint"))
    request = Request(
        topic=_text(data.get("topic")),
        volume=_num(data.get("volume")),
        audience=_text(data.get("audience")),
        entry_level=_text(data.get("entryLevel")),
        form=_text(data.get("form")),
        attestation=_text(data.get("attestation")),
        min_practice_hours=None if data.get("selfStudyOnly") is True else _num(data.get("minPracticeHours")),
        attestation_hours=_num(data.get("attestationHours")),
        self_study_only=data.get("selfStudyOnly") is True,
        required_topics=_texts(data.get("requiredTopics")),
        extra_requirements=_texts(data.get("extraRequirements")),
        template=template,
        template_reason=reason,
        reference_topics=topic_titles(references or []),
    )
    if summary:
        filled = {"volume": request.volume, "audience": request.audience, "entryLevel": request.entry_level,
                  "form": request.form, "attestation": request.attestation}
        low = text.lower()
        # Модель могла приписать файлу то, что методист сам написал в запросе: такие поля не помечаются
        request.param_sources = {f: "reference" for f in _texts(data.get("fromReference"))
                                 if f in REFERENCE_FIELDS and filled[f] and _shown_only_in_files(filled[f], low)}
    return request


def build_questions(request: Request) -> List[Dict[str, object]]:
    """Не больше пяти вопросов и только о том, чего нет в запросе."""
    return [
        {"id": f, "required": f in ("template", "volume"), **QUESTIONS[f]}  # type: ignore[arg-type]
        for f in request.missing()[:MAX_QUESTIONS]
    ]


def apply_answers(request: Request, answers: Dict[str, str]) -> Request:
    """Ответы методиста по id вопроса. Пустой ответ не меняет запрос."""
    r = Request.from_dict(request.to_dict())
    for key, raw in answers.items():
        value = _text(raw)
        if not value:
            continue
        if key == "template":
            low = value.lower()
            if any(w in low for w in PROFESSIONAL):
                r.template, r.template_reason = "dpp_pk", "Выбрано методистом."
            elif any(w in low for w in GENERAL):
                r.template, r.template_reason = "dop", "Выбрано методистом."
        elif key == "volume":
            digits = "".join(ch for ch in value.split()[0] if ch.isdigit())
            if digits:
                r.volume = float(digits)
        elif key == "entryLevel":
            r.entry_level = value
        elif key == "attestation":
            r.attestation = value
        elif key == "form":
            r.form = value
        elif key == "audience":
            r.audience = value
    return r
