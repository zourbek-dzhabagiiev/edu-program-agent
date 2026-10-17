from __future__ import annotations

PRO = "GigaChat/GigaChat-3-Pro"
REASONING = "ai-sage/GigaChat3.5-432B-A28B-Reasoning"
EMBEDDINGS = "ai-sage/Giga-Embeddings-instruct-3B"

# Рубли за 1 млн токенов: (вход, выход). Источник: страница ВМ, 17.10.2026.
PRICES = {
    PRO: (73.03, 176.39),
    REASONING: (96.22, 288.60),
    EMBEDDINGS: (32.22, 0.0),
}

REASONING_MIN_MAX_TOKENS = 1000


def cost_rub(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    if model not in PRICES:
        raise KeyError(f"Неизвестная модель: {model}")
    price_in, price_out = PRICES[model]
    return (prompt_tokens * price_in + completion_tokens * price_out) / 1_000_000
