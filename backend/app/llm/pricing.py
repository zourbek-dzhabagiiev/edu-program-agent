from __future__ import annotations

from .catalog import EMBEDDINGS, MODELS, PRO, REASONING

PRICES = {name: info["price"] for name, info in MODELS.items()}

REASONING_MIN_MAX_TOKENS = 1000


def cost_rub(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    if model not in PRICES:
        raise KeyError(f"Неизвестная модель: {model}")
    price_in, price_out = PRICES[model]
    return (prompt_tokens * price_in + completion_tokens * price_out) / 1_000_000
