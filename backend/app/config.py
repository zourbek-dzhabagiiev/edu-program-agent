"""Все настройки агента в одном месте. Окружение читается один раз; в тестах кэш сбрасывается через get_settings.cache_clear()."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    review_mode: str = "reasoning"
    assessment_workers: int = 3
    max_heavy_steps: int = 2
    attestation_enabled: bool = True
    extras_enabled: bool = True
    daily_limit_rub: float = 100.0
    stop_ratio: float = 0.95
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
    api_token: str = ""
    rate_limit_per_hour: int = 10
    max_topics: int = 30
    max_questions: int = 5
    min_items_per_outcome: int = 2
    similar_threshold: float = 0.85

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
        daily_limit_rub=float(os.environ.get("LLM_DAILY_LIMIT_RUB", "100")),
        stop_ratio=float(os.environ.get("LLM_STOP_RATIO", "0.95")),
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
        api_token=os.environ.get("API_TOKEN", "").strip(),
        rate_limit_per_hour=max(1, int(os.environ.get("RATE_LIMIT_PER_HOUR", "10"))),
    )
