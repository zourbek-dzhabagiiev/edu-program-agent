import json
import os

import pytest

from app.llm.catalog import gateway_settings
from app.llm.errors import GatewayError

_facts = {"models": [], "cost_rub": 0.0}


@pytest.fixture(scope="session")
def live_facts():
    return _facts


@pytest.fixture(scope="session", autouse=True)
def require_gateway():
    try:
        gateway_settings()
    except GatewayError:
        pytest.skip("Нет адреса и ключа шлюза (LLM_BASE_URL и LLM_API_KEY)")


def pytest_sessionfinish(session, exitstatus):
    path = os.environ.get("LIVE_FACTS_PATH")
    if path:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(_facts, f, ensure_ascii=False)
