"""Реестр проверок, которые навык может указать в поле `checks`: только имена отсюда, произвольный код подключить нельзя."""
from __future__ import annotations

from typing import Callable, Dict

from app.validators.context import check_context
from app.validators.assessment import check_module_assessment
from app.validators.lectures import check_lectures
from app.validators.skeleton import check_skeleton
from app.validators.sources import check_literature
from app.validators.workprogram import check_summaries

CHECKS: Dict[str, Callable] = {
    "check_skeleton": check_skeleton,
    "check_module_assessment": check_module_assessment,
    "check_lectures": check_lectures,
    "check_literature": check_literature,
    "check_summaries": check_summaries,
    "check_context": check_context,
}
