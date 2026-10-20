"""Статусы разделов шаблона после сборки документа. Сами разделы лежат в templates/*.json (номер, название, ключ содержимого;
ключ None: агент раздел не формирует)."""
from __future__ import annotations

from typing import Dict, List, Tuple

from .registry import get_template

def template_sections(template: str) -> List[Tuple[str, str, object]]:
    return [(s["number"], s["title"], s["key"]) for s in get_template(template)["sections"]]


# Что с разделом после сборки документа. requisites: поля намеренно пустые (ФИО, подписи, реквизиты).
ALWAYS_FILLED = {"goal", "audience", "form", "volume", "outcomes", "plan", "thematic", "document"}


def section_status(template: str, has_attestation_criteria: bool, lectures: str = "none", has_workprograms: bool = False,
                   has_literature: bool = False, basis_ok: bool = False, calendar_built: bool = False,
                   has_annotation: bool = False, has_competencies: bool = False, has_kit: bool = False) -> List[Dict[str, str]]:
    """lectures: none, partial или full: готовы ли планы лекций для модулей с лекциями.
    basis_ok: все акты и профстандарты основания разработки подтверждены."""
    out = []
    for num, title, key in template_sections(template):
        if key in ALWAYS_FILLED:
            status = "filled"
        elif key == "attestation":
            status = "filled" if has_attestation_criteria else "partial"
        elif key == "methods":
            status = {"full": "filled", "partial": "partial"}.get(lectures, "partial" if has_workprograms else "empty")
        elif key == "literature":
            status = "partial" if has_literature else "empty"  # ссылки проверены кодом, но существование книг и содержание подтверждает методист
        elif key == "calendar":
            status = "filled" if calendar_built else "partial"  # без чисел в запросе недели и даты задаёт методист
        elif key == "annotation":
            status = "filled" if has_annotation else "empty"
        elif key == "competencies":
            status = "filled" if has_competencies else "empty"
        elif key in ("equipment", "organization"):
            status = "filled"
        elif key == "resources":
            status = "filled" if has_kit else "partial"
        elif key == "staff":
            status = "requisites"
        elif key == "basis":
            status = "filled" if basis_ok else "unconfirmed"
        else:
            status = "empty"
        out.append({"number": num, "title": title, "status": status})
    return out
