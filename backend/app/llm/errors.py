from __future__ import annotations


class LLMError(Exception):
    pass


class BudgetExceeded(LLMError):
    pass


class TruncatedResponse(LLMError):
    """Ответ оборван по max_tokens: для рассуждающей модели это значит, что токены ушли на рассуждение."""


class ForbiddenProvider(LLMError):
    """Модель или адрес вне каталога Cloud.ru Evolution Foundation Models и шлюза хакатона."""


class GatewayError(LLMError):
    """Шлюз недоступен, не настроен или ответил ошибкой."""
