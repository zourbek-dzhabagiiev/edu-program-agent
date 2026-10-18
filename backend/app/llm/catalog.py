from __future__ import annotations

import os
from typing import Tuple
from urllib.parse import urlparse

from .errors import ForbiddenProvider, GatewayError

CATALOG = "Cloud.ru Evolution Foundation Models"
FAMILY = "GigaChat"

PRO = "GigaChat/GigaChat-3-Pro"
REASONING = "ai-sage/GigaChat3.5-432B-A28B-Reasoning"
EMBEDDINGS = "ai-sage/Giga-Embeddings-instruct-3B"

# Рубли за 1 млн токенов (вход, выход). Источник: страница ВМ, 17.10.2026.
MODELS = {
    PRO: {
        "purpose": "Основная рабочая модель: без рассуждений, структурированный вывод",
        "price": (73.03, 176.39),
        "catalog": CATALOG,
        "family": FAMILY,
    },
    REASONING: {
        "purpose": "Рассуждающая модель для сложных шагов (рецензия ключей)",
        "price": (96.22, 288.60),
        "catalog": CATALOG,
        "family": FAMILY,
    },
    EMBEDDINGS: {
        "purpose": "Эмбеддинги",
        "price": (32.22, 0.0),
        "catalog": CATALOG,
        "family": FAMILY,
    },
}

ALLOWED_HOST = "llm-gateway.example.com"
ALLOWED_HOST_SUFFIX = ".cloud.ru"


def ensure_allowed_model(model: str) -> None:
    if model not in MODELS:
        raise ForbiddenProvider(
            f"Модель {model} не входит в каталог {CATALOG}; разрешены: {', '.join(MODELS)}"
        )


def ensure_allowed_base_url(url: str) -> None:
    parsed = urlparse(url or "")
    host = (parsed.hostname or "").lower()
    ok_host = host == ALLOWED_HOST or host.endswith(ALLOWED_HOST_SUFFIX)
    if parsed.scheme != "https" or not ok_host:
        raise ForbiddenProvider(
            f"Адрес {host or url} не является шлюзом Cloud.ru; разрешены {ALLOWED_HOST} и *{ALLOWED_HOST_SUFFIX} по https"
        )


def gateway_settings() -> Tuple[str, str]:
    """Адрес и ключ шлюза Cloud.ru.

    Имена OPENAI_* заданы организаторами хакатона для шлюза Cloud.ru. Запросы в OpenAI не отправляются:
    адрес проверяет ensure_allowed_base_url.
    """
    base_url = os.environ.get("LLM_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
    api_key = os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if not base_url or not api_key:
        raise GatewayError("Не заданы адрес и ключ шлюза: нужны LLM_BASE_URL и LLM_API_KEY")
    return base_url, api_key
