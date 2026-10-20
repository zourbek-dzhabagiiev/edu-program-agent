"""Проверка аннотации и перечня программного обеспечения: длина, язык, отсутствие ФИО, структура списка."""
from __future__ import annotations

from typing import Any, List

from .language import check_language
from .requisites import check_requisites

MIN_ANNOTATION = 300
MAX_ANNOTATION = 1500
MAX_SOFTWARE = 8
MAX_NAME = 80
MAX_PURPOSE = 200


def check_context(data: Any) -> List[str]:
    if not isinstance(data, dict):
        return ["ожидался объект с полями annotation и software"]
    errors: List[str] = []
    text = str(data.get("annotation") or "").strip()
    if not MIN_ANNOTATION <= len(text) <= MAX_ANNOTATION:
        errors.append(f"Аннотация должна быть длиной от {MIN_ANNOTATION} до {MAX_ANNOTATION} знаков, сейчас {len(text)}")
    if text:
        if check_language([("annotation", text)])["flagged"]:
            errors.append("Аннотация должна быть на русском языке")
        if check_requisites([("annotation", text)])["found"]:
            errors.append("В аннотации не должно быть ФИО и подписей")
    software = data.get("software")
    if not isinstance(software, list):
        return errors + ["software должен быть списком"]
    if len(software) > MAX_SOFTWARE:
        errors.append(f"Программного обеспечения не больше {MAX_SOFTWARE} позиций, получено {len(software)}")
    for i, s in enumerate(software, 1):
        name = str(s.get("name") or "").strip() if isinstance(s, dict) else ""
        purpose = str(s.get("purpose") or "").strip() if isinstance(s, dict) else ""
        if not name or len(name) > MAX_NAME:
            errors.append(f"Позиция {i}: название от 1 до {MAX_NAME} знаков")
        if not purpose or len(purpose) > MAX_PURPOSE:
            errors.append(f"Позиция {i}: назначение от 1 до {MAX_PURPOSE} знаков")
    return errors
