"""Тексты для методиста: внутренние ошибки не показываются как есть, подробности уходят в журнал."""
from __future__ import annotations

import uuid

from app.logs import log


def gateway_failure(e: BaseException, where: str) -> str:
    log.warning("Сбой обращения к шлюзу в %s: %s: %s", where, type(e).__name__, e)
    return "Сервис генерации текста не ответил. Повторите шаг через минуту; готовая часть сохранена."


def budget_failure() -> str:
    return "Дневной лимит генерации исчерпан. Повторите шаг завтра; готовая часть сохранена."


def internal_failure(e: BaseException, where: str) -> str:
    ref = uuid.uuid4().hex[:8]
    log.error("Internal failure %s in %s: %r", ref, where, e, exc_info=e)
    return (f"Шаг не выполнен из-за внутренней ошибки (номер обращения {ref}). "
            "Повторите действие; если ошибка повторится, найдите номер в журнале службы.")
