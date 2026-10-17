"""Ручная проверка шлюза Cloud.ru. Тратит копейки. Нужны OPENAI_BASE_URL и OPENAI_API_KEY в окружении.

Запуск из корня репозитория:  .venv/bin/python scripts/llm_smoke.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.llm import PRO, LLMClient, OpenAICompatibleBackend, UsageTracker  # noqa: E402

backend = OpenAICompatibleBackend()
print("Модели на шлюзе:", backend.list_models())

usage = UsageTracker()
res = LLMClient(backend, usage).complete(
    [{"role": "user", "content": "Ответь одним словом: «готов»."}], step="smoke", model=PRO, max_tokens=20
)
print("Ответ:", res.text)
print(f"Токены: вход {res.prompt_tokens}, выход {res.completion_tokens}, стоимость {res.cost_rub:.5f} ₽")
