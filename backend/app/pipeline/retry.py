from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, List


@dataclass
class ValidatedResult:
    value: Any
    errors: List[str]
    attempts: int
    notes: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def generate_validated(
    generate: Callable[[List[str]], str],
    parse: Callable[[str], Any],
    validate: Callable[[Any], List[str]],
    max_attempts: int = 3,
) -> ValidatedResult:
    """Модель предлагает, код проверяет. Список ошибок прошлой попытки передаётся в generate.
    Если за max_attempts не сошлось, возвращается последний результат с ошибками: шаг показывает их, а не скрывает."""
    errors: List[str] = []
    value: Any = None
    for attempt in range(1, max_attempts + 1):
        text = generate(errors)
        try:
            value = parse(text)
        except ValueError as e:
            value = None
            errors = [f"Ответ не разобран как JSON: {e}"]
            continue
        errors = validate(value)
        if not errors:
            return ValidatedResult(value, [], attempt)
    return ValidatedResult(value, errors, max_attempts)
