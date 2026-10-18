from __future__ import annotations

import time

from .errors import StepTimeout


class Deadline:
    """Срок шага: LLMClient проверяет его перед каждым вызовом модели."""

    def __init__(self, seconds: float, label: str = "Шаг"):
        self.started = time.time()
        self.until = self.started + seconds
        self.seconds = seconds
        self.label = label

    def expired(self) -> bool:
        return time.time() >= self.until

    def message(self) -> str:
        minutes = max(1, int(round(self.seconds / 60)))
        return f"{self.label} не уложился в {minutes} мин. Готовая часть сохранена, можно повторить."

    def check(self) -> None:
        if self.expired():
            raise StepTimeout(self.message())
