"""Шаги «Приём» и «Уточнения»: модель разбирает запрос, шаблон и вопросы определяет код."""
from __future__ import annotations

import math
import re
from typing import Dict, List, Optional, Tuple

from app.ingest import Reference, digest, topic_titles
from app.llm import LLMClient, parse_json
from app.config import get_settings
from app.models import Request
from app.skills.loader import load_skill
from app.textsafe import clean_text
from app.templates.registry import first_keyword, matching_templates, template_by_hint


MAX_VOLUME = 2000  # защита от опечатки (лишний ноль), в нормах максимума нет; кейс проверяет 16–500 часов

QUESTIONS: Dict[str, Dict[str, object]] = {
    "template": {
        "label": "Какая это программа: повышение квалификации или общеразвивающая?",
        "hint": "От этого зависит шаблон документа. Для повышения квалификации нужны профстандарты и выдаётся удостоверение.",
        "placeholder": "Например, повышение квалификации",
    },
    "volume": {
        "label": "Сколько часов должна занимать программа?",
        "hint": "Итог вместе с аттестацией сойдётся ровно с этим числом.",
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
def select_template(text: str, kind_hint: Optional[str]) -> Tuple[Optional[str], str]:
    """Шаблон выбирает код по признакам в запросе. Если признаки спорят или их нет, берётся подсказка модели; без неё шаблон не выбран."""
    found = matching_templates(text)
    if len(found) == 1:
        word = first_keyword(found[0], text)
        return found[0]["id"], f"В запросе сказано: «{word}»." if word else "В запросе есть признаки этого шаблона."
    hinted = template_by_hint(kind_hint)
    if hinted:
        return hinted["id"], hinted.get("hintReason", "По смыслу запроса выбран этот шаблон.")
    return None, ""


def _text(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None


def _texts(v, limit: int = 12) -> List[str]:
    return [x.strip() for x in v if isinstance(x, str) and x.strip()][:limit] if isinstance(v, list) else []


def _bounded(v, low: float, high: float, whole: bool = False) -> Optional[float]:
    n = _num(v)
    if n is None or not math.isfinite(n) or not low <= n <= high or (whole and n != int(n)):
        return None
    return int(n) if whole else n


_NUMBER_WORDS = "одну|одна|две|два|три|четыре|пять|шесть|семь|восемь|девять|десять|одиннадцать|двенадцать"
_WEEKS_NAMED = re.compile(rf"(?:\d+|{_NUMBER_WORDS})\s*[-–]?\s*(?:недел|нед\b)|недел\w*\s*[:=—–-]?\s*\d")


def _weeks_in_text(text: str) -> bool:
    """Срок в неделях назван прямо. «Два раза в неделю» срок не задаёт."""
    return bool(_WEEKS_NAMED.search(text.lower().replace("ё", "е")))


_HOURS = re.compile(
    r"(?<![\d.,])(\d{1,4})\s*[-–]?\s*(?:академическ\w*\s+|ак\.?\s*)?"
    r"(?:час(?:а|ов\w*|ам|ами|ах|у|ы)?(?![а-я])|ч(?![а-я]))"
)


def volumes_in_text(text: str) -> List[int]:
    """Числа, похожие на объём программы. Часы одного занятия («по 2 часа») и часы в неделю или день не считаются."""
    low = text.lower().replace("ё", "е")
    found: List[int] = []
    for m in _HOURS.finditer(low):
        if low[max(0, m.start() - 3):m.start()] == "по ":
            continue
        if re.search(r"в\s+(?:неделю|день)", low[m.end():m.end() + 15]):
            continue
        n = int(m.group(1))
        if n not in found:
            found.append(n)
    return found


def _check_volume(request: Request, text: str) -> None:
    """Объём модели сверяется с текстом запроса: единственное число в тексте важнее догадки модели.
    Объём из файла методиста не трогается."""
    if "volume" in request.param_sources:
        return
    in_text = [n for n in volumes_in_text(text) if 1 <= n <= MAX_VOLUME]
    if len(in_text) == 1 and request.volume != in_text[0]:
        request.volume = float(in_text[0])
        request.parse_notes.append(f"Объём взят из текста запроса: {in_text[0]} ч.")


# Пожелания, по которым код потом строит части комплекта: модель их иногда склеивает с аттестацией или теряет
_WISHES = (
    (re.compile(r"(?:итогов\w*\s+)?тест\w*\s+(?:на|из)\s+\d+\s+(?:тестов\w*\s+)?вопрос\w*", re.IGNORECASE),
     re.compile(r"тест.*\d+\s+(?:тестов\w*\s+)?вопрос", re.IGNORECASE)),
    (re.compile(r"(?:слайд|презентац)\w*(?:(?!\s+и\s+(?:итогов|тест))[^.;!?\n,])*", re.IGNORECASE),
     re.compile(r"слайд|презентац", re.IGNORECASE)),
)


def _restore_wishes(request: Request, text: str) -> None:
    """Итоговый тест с числом вопросов и слайды, названные в тексте, попадают в пожелания, если модель их не записала."""
    for find, named in _WISHES:
        if any(named.search(w) for w in request.extra_requirements):
            continue
        m = find.search(text)
        if m:
            request.extra_requirements.append(m.group(0).strip())


REFERENCE_FIELDS = ("volume", "audience", "entryLevel", "form", "attestation")


def _shown_only_in_files(value, request_text: str) -> bool:
    if isinstance(value, float):
        return str(int(value)) not in re.findall(r"\d+", request_text)
    return str(value).lower() not in request_text


def parse_request(client: LLMClient, text: str, references: Optional[List[Reference]] = None) -> Request:
    summary = digest(references or [])
    user = text if not summary else f"{text}\n\nМатериалы методиста (выжимка):\n{summary}"
    reply = client.complete(
        [{"role": "system", "content": load_skill("intake").body}, {"role": "user", "content": user}],
        step="intake",
        max_tokens=get_settings().max_tokens_intake,
        temperature=0,
        json_mode=True,
    )
    data = parse_json(reply.text)
    template, reason = select_template(text, data.get("kindHint"))
    request = Request(
        topic=_text(data.get("topic")),
        volume=_bounded(data.get("volume"), 1, MAX_VOLUME),
        audience=_text(data.get("audience")),
        entry_level=_text(data.get("entryLevel")),
        form=_text(data.get("form")),
        attestation=_text(data.get("attestation")),
        min_practice_hours=None if data.get("selfStudyOnly") is True else _num(data.get("minPracticeHours")),
        attestation_hours=_num(data.get("attestationHours")),
        self_study_only=data.get("selfStudyOnly") is True,
        duration_weeks=_bounded(data.get("durationWeeks"), 1, 52, whole=True) if _weeks_in_text(text) else None,
        sessions_per_week=_bounded(data.get("sessionsPerWeek"), 1, 7, whole=True),
        session_hours=_bounded(data.get("sessionHours"), 1, 8),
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
    _check_volume(request, text)
    _restore_wishes(request, text)
    return request


def build_questions(request: Request) -> List[Dict[str, object]]:
    """Не больше пяти вопросов и только о том, чего нет в запросе."""
    return [
        {"id": f, "required": f in ("template", "volume"), **QUESTIONS[f]}  # type: ignore[arg-type]
        for f in request.missing()[:get_settings().max_questions]
    ]


def apply_answers(request: Request, answers: Dict[str, str]) -> Request:
    """Ответы методиста по id вопроса. Пустой ответ не меняет запрос."""
    r = Request.from_dict(request.to_dict())
    for key, raw in answers.items():
        value = clean_text(raw) if isinstance(raw, str) else ""
        if not value:
            continue
        if key == "template":
            chosen = matching_templates(value)
            if chosen:
                r.template, r.template_reason = chosen[0]["id"], "Выбрано методистом."
        elif key == "volume":
            digits = "".join(ch for ch in value.split()[0] if ch.isdecimal())
            if digits and math.isfinite(float(digits)) and float(digits) >= 1:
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
