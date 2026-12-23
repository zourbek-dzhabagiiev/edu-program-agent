from __future__ import annotations


class LLMError(Exception):
    pass


class StepStopped(LLMError):
    """Шаг надо остановить, не продолжая вызовы модели: исчерпан бюджет или вышло время."""


class BudgetExceeded(StepStopped):
    pass


class TruncatedResponse(LLMError):
    """Ответ оборван по max_tokens: для рассуждающей модели это значит, что токены ушли на рассуждение."""


class ForbiddenProvider(LLMError):
    """Модель или адрес вне каталога Cloud.ru Evolution Foundation Models или адрес не в домене cloud.ru."""


class GatewayError(LLMError):
    """Шлюз недоступен, не настроен или ответил ошибкой."""


class StepTimeout(StepStopped):
    """Шаг не уложился в предельное время; готовая часть сохраняется."""
