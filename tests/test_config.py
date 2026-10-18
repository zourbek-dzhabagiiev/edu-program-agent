from app.config import Settings, get_settings


def test_defaults_match_previous_values(monkeypatch):
    for k in ("LLM_REVIEW_MODEL", "ASSESSMENT_WORKERS", "ASSESSMENT_ATTESTATION", "ASSESSMENT_EXTRAS", "LLM_DAILY_LIMIT_RUB", "LLM_STOP_RATIO",
              "LLM_CACHE", "ACADEMIC_HOUR_MIN", "COPY_WARN", "COPY_ERROR", "LLM_TIMEOUT_S"):
        monkeypatch.delenv(k, raising=False)
    get_settings.cache_clear()
    s = get_settings()
    assert s == Settings(data_dir=s.data_dir, attestation_enabled=True)
    assert (s.assessment_workers, s.daily_limit_rub, s.stop_ratio, s.academic_hour_min) == (3, 100.0, 0.95, 45)
    assert (s.copy_warn, s.copy_error, s.max_topics, s.max_questions) == (0.15, 0.30, 30, 5)
    assert (s.min_items_per_outcome, s.similar_threshold, s.llm_timeout_s) == (2, 0.85, 120)
    assert s.review_uses_reasoning and not s.cache_enabled


def test_environment_overrides(monkeypatch):
    monkeypatch.setenv("LLM_REVIEW_MODEL", "pro")
    monkeypatch.setenv("ASSESSMENT_WORKERS", "2")
    monkeypatch.setenv("ASSESSMENT_ATTESTATION", "0")
    monkeypatch.setenv("LLM_CACHE", "1")
    get_settings.cache_clear()
    s = get_settings()
    assert not s.review_uses_reasoning
    assert s.assessment_workers == 2 and not s.attestation_enabled and s.cache_enabled
