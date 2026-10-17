from __future__ import annotations


class LLMError(Exception):
    pass


class BudgetExceeded(LLMError):
    pass


class TruncatedResponse(LLMError):
    """Ответ оборван по max_tokens: для рассуждающей модели это значит, что токены ушли на рассуждение."""
