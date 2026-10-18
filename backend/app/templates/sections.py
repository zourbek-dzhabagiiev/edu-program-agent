"""Обязательные разделы шаблонов АЦР (по образцам из data/md/, приложение A спецификации).
Кортеж: номер, название, ключ содержимого, которое умеет заполнять агент (None: агент раздел не формирует)."""
from __future__ import annotations

from typing import Dict, List

DOP_SECTIONS = [
    ("1.1", "Актуальность программы", None),
    ("1.2", "Категории обучающихся", "audience"),
    ("1.3", "Цель и задачи", "goal"),
    ("1.4", "Сроки реализации", "volume"),
    ("1.5", "Планируемые результаты", "outcomes"),
    ("1.6", "Календарный учебный график", "calendar"),
    ("2.1", "Учебный план", "plan"),
    ("2.2", "Учебно-тематический план", "thematic"),
    ("2.3", "Оценочные материалы", "attestation"),
    ("2.4", "Методические материалы", "methods"),
    ("3.1", "Материально-технические условия", None),
    ("3.2", "Учебно-методическое и информационное обеспечение", None),
    ("3.3", "Литература (основная, дополнительная, интернет-ресурсы)", "literature"),
    ("3.4", "Кадровое обеспечение", "staff"),
]

DPP_SECTIONS = [
    ("1.1", "Аннотация", None),
    ("1.2", "Цель", "goal"),
    ("1.3", "Планируемые результаты обучения", "outcomes"),
    ("1.4", "Основания разработки (нормативная база, профессиональные стандарты)", "basis"),
    ("1.5", "Профессиональные компетенции", None),
    ("1.6", "Требования к слушателям", "audience"),
    ("1.7", "Форма обучения", "form"),
    ("1.8", "Объём программы", "volume"),
    ("1.9", "Выдаваемый документ", "document"),
    ("2.1", "Учебный план", "plan"),
    ("2.2", "Учебно-тематический план", "thematic"),
    ("2.3", "Календарный учебный график", "calendar"),
    ("2.4", "Рабочие программы дисциплин", "methods"),
    ("2.5", "Оценка качества освоения программы", "attestation"),
    ("3.1", "Материально-техническое обеспечение", None),
    ("3.2", "Учебно-методическое обеспечение (нормативные документы, литература, интернет-ресурсы, ПО)", "literature"),
    ("3.3", "Организация образовательного процесса", None),
    ("3.4", "Кадровое обеспечение", "staff"),
]

# Что с разделом после сборки документа. requisites: поля намеренно пустые (ФИО, подписи, реквизиты).
ALWAYS_FILLED = {"goal", "audience", "form", "volume", "outcomes", "plan", "thematic", "document"}


def section_status(template: str, has_attestation_criteria: bool, lectures: str = "none") -> List[Dict[str, str]]:
    """lectures: none, partial или full: готовы ли планы лекций для модулей с лекциями."""
    sections = DPP_SECTIONS if template == "dpp_pk" else DOP_SECTIONS
    out = []
    for num, title, key in sections:
        if key in ALWAYS_FILLED:
            status = "filled"
        elif key == "attestation":
            status = "filled" if has_attestation_criteria else "partial"
        elif key == "methods":
            status = {"full": "filled", "partial": "partial"}.get(lectures, "empty")
        elif key == "calendar":
            status = "partial"  # последовательность строится кодом, недели и даты задаёт методист
        elif key == "staff":
            status = "requisites"
        elif key == "basis":
            status = "unconfirmed"
        else:
            status = "empty"
        out.append({"number": num, "title": title, "status": status})
    return out
