import os

# Подставная модель отвечает по порядку вызовов: модули идут по очереди, критерии аттестации отдельным тестам.
os.environ.setdefault("ASSESSMENT_WORKERS", "1")
os.environ.setdefault("ASSESSMENT_ATTESTATION", "0")
os.environ.setdefault("ASSESSMENT_EXTRAS", "0")

import pytest


@pytest.fixture(autouse=True)
def _fresh_settings():
    from app.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
