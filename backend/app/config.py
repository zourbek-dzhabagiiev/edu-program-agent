"""Все настройки агента в одном месте. Окружение читается один раз; в тестах кэш сбрасывается через get_settings.cache_clear()."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Sequence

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


class ConfigError(ValueError):
    """Неверное значение настройки: служба не стартует, текст называет переменную."""


_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


def _raw(name: str) -> Optional[str]:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return None
    return value.strip()


def _fail(name: str, expected: str, raw: str) -> ConfigError:
    return ConfigError(f"Настройка {name}: ожидается {expected}, получено «{raw}». Исправьте .env или переменные службы.")


def _number(name: str, default, low, high, cast, kind: str):
    raw = _raw(name)
    if raw is None:
        return default
    try:
        value = cast(raw)
    except ValueError:
        raise _fail(name, f"{kind} от {low} до {high}", raw) from None
    if not low <= value <= high:
        raise _fail(name, f"{kind} от {low} до {high}", raw)
    return value


def _int(name: str, default: int, low: int, high: int) -> int:
    return _number(name, default, low, high, int, "целое число")


def _float(name: str, default: float, low: float, high: float) -> float:
    return _number(name, default, low, high, float, "число")


def _bool(name: str, default: bool) -> bool:
    raw = _raw(name)
    if raw is None:
        return default
    word = raw.lower()
    if word in _TRUE:
        return True
    if word in _FALSE:
        return False
    raise _fail(name, "одно из: 1, 0, true, false, yes, no, on, off", raw)


def _choice(name: str, default: str, allowed: Sequence[str]) -> str:
    raw = _raw(name)
    if raw is None:
        return default
    if raw.lower() not in allowed:
        raise _fail(name, "одно из: " + ", ".join(allowed), raw)
    return raw.lower()


def _str(name: str, default: str) -> str:
    raw = _raw(name)
    return default if raw is None else raw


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
    max_tokens_context: int = 1500
    api_token: str = ""
    secret_key: str = ""
    trust_proxy: bool = False
    legacy_projects_public: bool = False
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
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "info"
    max_reference_files: int = 5
    max_reference_mb: int = 10
    max_pdf_pages: int = 200
    watchdog_period_s: int = 15
    watchdog_grace_s: int = 60

    @property
    def review_uses_reasoning(self) -> bool:
        return self.review_mode != "pro"


def _load_settings() -> Settings:
    s = Settings(
        review_mode=_choice("LLM_REVIEW_MODEL", "reasoning", ("reasoning", "pro")),
        assessment_workers=_int("ASSESSMENT_WORKERS", 3, 1, 8),
        max_heavy_steps=_int("MAX_HEAVY_STEPS", 2, 1, 8),
        attestation_enabled=_bool("ASSESSMENT_ATTESTATION", True),
        extras_enabled=_bool("ASSESSMENT_EXTRAS", True),
        cache_enabled=_bool("LLM_CACHE", False),
        data_dir=Path(_str("DATA_DIR", str(ROOT / "data"))),
        academic_hour_min=_int("ACADEMIC_HOUR_MIN", 45, 30, 60),
        copy_warn=_float("COPY_WARN", 0.15, 0, 1),
        copy_error=_float("COPY_ERROR", 0.30, 0, 1),
        llm_timeout_s=_int("LLM_TIMEOUT_S", 120, 10, 600),
        step_timeout_intake=_int("STEP_TIMEOUT_INTAKE", 60, 10, 600),
        step_timeout_skeleton=_int("STEP_TIMEOUT_SKELETON", 180, 30, 1800),
        step_timeout_kit=_int("STEP_TIMEOUT_KIT", 1200, 60, 7200),
        step_timeout_lectures=_int("STEP_TIMEOUT_LECTURES", 300, 30, 3600),
        max_tokens_intake=_int("MAX_TOKENS_INTAKE", 600, 100, 4000),
        max_tokens_skeleton=_int("MAX_TOKENS_SKELETON", 16000, 1000, 32000),
        max_tokens_module=_int("MAX_TOKENS_MODULE", 6000, 1000, 16000),
        max_tokens_topup=_int("MAX_TOKENS_TOPUP", 3000, 500, 8000),
        max_tokens_task=_int("MAX_TOKENS_TASK", 2500, 500, 8000),
        max_tokens_review=_int("MAX_TOKENS_REVIEW", 5000, 500, 16000),
        max_tokens_review_reasoning=_int("MAX_TOKENS_REVIEW_REASONING", 9000, 1000, 32000),
        max_tokens_attestation=_int("MAX_TOKENS_ATTESTATION", 2000, 500, 8000),
        max_tokens_literature=_int("MAX_TOKENS_LITERATURE", 2500, 500, 8000),
        max_tokens_context=_int("MAX_TOKENS_CONTEXT", 1500, 500, 4000),
        api_token=_str("API_TOKEN", ""),
        secret_key=_str("SECRET_KEY", ""),
        trust_proxy=_bool("TRUST_PROXY", False),
        legacy_projects_public=_bool("LEGACY_PROJECTS_PUBLIC", False),
        rate_limit_per_hour=_int("RATE_LIMIT_PER_HOUR", 0, 0, 10000),
        baseline_weeks_min=_int("BASELINE_WEEKS_MIN", 2, 1, 52),
        baseline_weeks_max=_int("BASELINE_WEEKS_MAX", 8, 1, 52),
        work_hours_per_week=_int("WORK_HOURS_PER_WEEK", 40, 1, 60),
        reference_text_ttl_hours=_int("REFERENCE_TEXT_TTL_HOURS", 24, 1, 720),
        data_retention_days=_int("DATA_RETENTION_DAYS", 0, 0, 3650),
        llm_cache_ttl_hours=_int("LLM_CACHE_TTL_HOURS", 24, 1, 720),
        max_request_chars=_int("MAX_REQUEST_CHARS", 20000, 1000, 200000),
        max_answer_chars=_int("MAX_ANSWER_CHARS", 500, 50, 5000),
        host=_str("HOST", "0.0.0.0"),
        port=_int("PORT", 8000, 1, 65535),
        log_level=_choice("LOG_LEVEL", "info", ("debug", "info", "warning", "error")),
        max_reference_files=_int("MAX_REFERENCE_FILES", 5, 1, 20),
        max_reference_mb=_int("MAX_REFERENCE_MB", 10, 1, 50),
        max_pdf_pages=_int("MAX_PDF_PAGES", 200, 1, 1000),
        watchdog_period_s=_int("WATCHDOG_PERIOD_S", 15, 5, 300),
        watchdog_grace_s=_int("WATCHDOG_GRACE_S", 60, 0, 600),
    )
    if s.copy_warn >= s.copy_error:
        raise ConfigError(f"Настройки COPY_WARN ({s.copy_warn}) и COPY_ERROR ({s.copy_error}): предупреждение должно быть меньше ошибки. Исправьте .env или переменные службы.")
    if s.baseline_weeks_min > s.baseline_weeks_max:
        raise ConfigError(f"Настройки BASELINE_WEEKS_MIN ({s.baseline_weeks_min}) и BASELINE_WEEKS_MAX ({s.baseline_weeks_max}): минимум не может быть больше максимума. Исправьте .env или переменные службы.")
    if s.secret_key and len(s.secret_key) < 32:
        raise ConfigError("Настройка SECRET_KEY: нужна строка не короче 32 знаков (например, вывод `openssl rand -hex 32`). Исправьте .env или переменные службы.")
    return s


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return _load_settings()
