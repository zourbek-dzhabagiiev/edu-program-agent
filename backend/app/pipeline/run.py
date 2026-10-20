"""Весь доступный конвейер одним вызовом (для прогона без интерфейса): Приём, закрытие вопросов, Каркас, проверки."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.ingest import Reference, hours_mismatches
from app.llm import LLMClient
from app.models import Request
from app.templates.registry import get_template

from .intake import QUESTIONS, VOLUME_RANGE, apply_answers, build_questions, parse_request
from .profstandards import select_candidates
from .skeleton import build_skeleton, final_checks

# Значения, которыми закрываются вопросы без ответа (из шаблона по умолчанию). Каждое попадает в список допущений ответа.
DEFAULTS: Dict[str, Any] = get_template(None)["defaults"]


def references_meta(references: List[Reference]) -> List[Dict[str, Any]]:
    """Описание файлов для проекта и отчёта: без текста, с найденными расхождениями часов в таблицах."""
    return [{**r.to_meta(), "mismatches": hours_mismatches(r)} for r in references]


def run_pipeline(client: LLMClient, text: str, answers: Optional[Dict[str, str]] = None,
                 references: Optional[List[Reference]] = None) -> Dict[str, Any]:
    request = parse_request(client, text, references)
    parsed_volume = request.volume
    if answers:
        request = apply_answers(request, answers)

    asked = build_questions(request)
    defaults = {q["id"]: DEFAULTS[q["id"]] for q in asked}
    request = apply_answers(request, defaults)
    assumptions = [
        {"field": q["id"], "question": QUESTIONS[q["id"]]["label"], "value": defaults[q["id"]],
         "note": "В запросе не указано, принято по умолчанию. Проверьте."}
        for q in asked
    ]
    for note in request.parse_notes if request.volume == parsed_volume else []:  # ответ методиста важнее заметки
        assumptions.append({"field": "volume", "question": "", "value": str(int(request.volume or 0)), "note": note})
    low, high = VOLUME_RANGE
    if request.volume and not low <= request.volume <= high:
        n = int(request.volume) if request.volume == int(request.volume) else request.volume
        assumptions.append({"field": "volume", "question": "", "value": str(n),
                            "note": f"Объём {n} ч вне диапазона {low}–{high} ч из требований кейса: проверьте запрос."})
    if any(q["id"] == "template" for q in asked):
        request.template_reason = "Шаблон не определён по запросу, принят по умолчанию."

    request.profstandard_candidates = select_candidates(request, references)
    result = build_skeleton(client, request)
    out: Dict[str, Any] = {
        "request": request.to_dict(),
        "assumptions": assumptions,
        "ok": result.ok,
        "attempts": result.attempts,
        "notes": result.notes,
        "errors": result.errors,
        "skeleton": None,
        "checks": None,
        "references": references_meta(references or []),
    }
    if result.value is not None:
        out["skeleton"] = result.value.to_dict()
        out["checks"] = final_checks(result.value, request).to_dict()
    return out
