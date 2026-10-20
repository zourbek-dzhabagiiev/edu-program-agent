"""Все настройки агента в одном месте. Окружение читается один раз; в тестах кэш сбрасывается через get_settings.cache_clear()."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]


def read_env_file(path: Path) -> Dict[str, str]:
    """Разбирает .env как данные: КЛЮЧ=значение, без подстановок и выполнения."""
    values: Dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or not key.replace("_", "").isalnum() or key[0].isdigit():
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


def load_env_file(path: Path) -> List[str]:
    """Ставит в окружение переменные из файла, которых там ещё нет; возвращает их имена."""
    if not path.is_file():
        return []
    loaded = []
    for key, value in read_env_file(path).items():
        if key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded


def env_file_warning(path: Path) -> Optional[str]:
    if path.is_file() and path.stat().st_mode & 0o077:
        return f"Файл {path.name} доступен другим пользователям: выполните chmod 600 {path.name}"
    return None


@dataclass(frozen=True)
class Settings:
    review_mode: str = "reasoning"
    assessment_workers: int = 3
    max_heavy_steps: int = 2
    attestation_enabled: bool = True
    extras_enabled: bool = True
    cache_enabled: bool = False
    data_dir: Path = ROOT / "data"
    academic_hour_min: int = 45
    copy_warn: float = 0.15
    copy_error: float = 0.30
    llm_timeout_s: int = 120
    step_timeout_intake: int = 60
    step_timeout_skeleton: int = 180
    step_timeout_kit: int = 1200
    step_timeout_lectures: int = 300
    max_tokens_intake: int = 600
    max_tokens_skeleton: int = 16000
    max_tokens_module: int = 6000
    max_tokens_topup: int = 3000
    max_tokens_task: int = 2500
    max_tokens_review: int = 5000
    max_tokens_review_reasoning: int = 9000
    max_tokens_attestation: int = 2000
    max_tokens_literature: int = 2500
    api_token: str = ""
    rate_limit_per_hour: int = 0
    max_topics: int = 30
    max_questions: int = 5
    min_items_per_outcome: int = 2
    similar_threshold: float = 0.85
    baseline_weeks_min: int = 2
    baseline_weeks_max: int = 8
    work_hours_per_week: int = 40
    reference_text_ttl_hours: int = 24
    data_retention_days: int = 0
    llm_cache_ttl_hours: int = 24
    max_request_chars: int = 20000
    max_answer_chars: int = 500

    @property
    def review_uses_reasoning(self) -> bool:
        return self.review_mode != "pro"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        review_mode=os.environ.get("LLM_REVIEW_MODEL", "reasoning"),
        assessment_workers=max(1, int(os.environ.get("ASSESSMENT_WORKERS", "3"))),
        max_heavy_steps=max(1, int(os.environ.get("MAX_HEAVY_STEPS", "2"))),
        attestation_enabled=os.environ.get("ASSESSMENT_ATTESTATION", "1") != "0",
        extras_enabled=os.environ.get("ASSESSMENT_EXTRAS", "1") != "0",
        cache_enabled=os.environ.get("LLM_CACHE") == "1",
        data_dir=Path(os.environ.get("DATA_DIR", str(ROOT / "data"))),
        academic_hour_min=max(1, int(os.environ.get("ACADEMIC_HOUR_MIN", "45"))),
        copy_warn=float(os.environ.get("COPY_WARN", "0.15")),
        copy_error=float(os.environ.get("COPY_ERROR", "0.30")),
        llm_timeout_s=int(os.environ.get("LLM_TIMEOUT_S", "120")),
        step_timeout_intake=max(1, int(os.environ.get("STEP_TIMEOUT_INTAKE", "60"))),
        step_timeout_skeleton=max(1, int(os.environ.get("STEP_TIMEOUT_SKELETON", "180"))),
        step_timeout_kit=max(1, int(os.environ.get("STEP_TIMEOUT_KIT", "1200"))),
        step_timeout_lectures=max(1, int(os.environ.get("STEP_TIMEOUT_LECTURES", "300"))),
        max_tokens_intake=max(100, int(os.environ.get("MAX_TOKENS_INTAKE", "600"))),
        max_tokens_skeleton=max(1000, int(os.environ.get("MAX_TOKENS_SKELETON", "16000"))),
        max_tokens_module=max(1000, int(os.environ.get("MAX_TOKENS_MODULE", "6000"))),
        max_tokens_topup=max(500, int(os.environ.get("MAX_TOKENS_TOPUP", "3000"))),
        max_tokens_task=max(500, int(os.environ.get("MAX_TOKENS_TASK", "2500"))),
        max_tokens_review=max(500, int(os.environ.get("MAX_TOKENS_REVIEW", "5000"))),
        max_tokens_review_reasoning=max(1000, int(os.environ.get("MAX_TOKENS_REVIEW_REASONING", "9000"))),
        max_tokens_attestation=max(500, int(os.environ.get("MAX_TOKENS_ATTESTATION", "2000"))),
        max_tokens_literature=max(500, int(os.environ.get("MAX_TOKENS_LITERATURE", "2500"))),
        api_token=os.environ.get("API_TOKEN", "").strip(),
        rate_limit_per_hour=max(0, int(os.environ.get("RATE_LIMIT_PER_HOUR", "0"))),
        baseline_weeks_min=max(1, int(os.environ.get("BASELINE_WEEKS_MIN", "2"))),
        baseline_weeks_max=max(1, int(os.environ.get("BASELINE_WEEKS_MAX", "8"))),
        work_hours_per_week=max(1, int(os.environ.get("WORK_HOURS_PER_WEEK", "40"))),
        reference_text_ttl_hours=max(1, int(os.environ.get("REFERENCE_TEXT_TTL_HOURS", "24"))),
        data_retention_days=max(0, int(os.environ.get("DATA_RETENTION_DAYS", "0"))),
        llm_cache_ttl_hours=max(1, int(os.environ.get("LLM_CACHE_TTL_HOURS", "24"))),
        max_request_chars=max(100, int(os.environ.get("MAX_REQUEST_CHARS", "20000"))),
        max_answer_chars=max(10, int(os.environ.get("MAX_ANSWER_CHARS", "500"))),
    )
