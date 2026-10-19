"""Тексты для методиста: внутренние ошибки не показываются как есть, подробности уходят в журнал."""
from __future__ import annotations

import logging
import uuid

log = logging.getLogger("uvicorn.error")


def internal_failure(e: BaseException, where: str) -> str:
    ref = uuid.uuid4().hex[:8]
    log.error("Internal failure %s in %s: %r", ref, where, e, exc_info=e)
    return (f"Шаг не выполнен из-за внутренней ошибки (номер обращения {ref}). "
            "Повторите действие; если ошибка повторится, сообщите команде номер.")
