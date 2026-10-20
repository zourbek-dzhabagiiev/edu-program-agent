import os

from app.config import Settings, env_file_warning, get_settings, load_env_file, read_env_file


def test_defaults_match_previous_values(monkeypatch):
    for k in ("LLM_REVIEW_MODEL", "ASSESSMENT_WORKERS", "ASSESSMENT_ATTESTATION", "ASSESSMENT_EXTRAS",
              "LLM_CACHE", "ACADEMIC_HOUR_MIN", "COPY_WARN", "COPY_ERROR", "LLM_TIMEOUT_S"):
        monkeypatch.delenv(k, raising=False)
    get_settings.cache_clear()
    s = get_settings()
    assert s == Settings(data_dir=s.data_dir, attestation_enabled=True)
    assert (s.assessment_workers, s.academic_hour_min) == (3, 45)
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


def test_read_env_file_is_data_not_code(tmp_path):
    marker = tmp_path / "touched"
    env = tmp_path / ".env"
    env.write_text(
        "# комментарий\n\nA=1\nexport B=\"два\"\nC='три'\nD=$(touch " + str(marker) + ")\nbad line\n1X=no\n",
        encoding="utf-8",
    )
    assert read_env_file(env) == {"A": "1", "B": "два", "C": "три", "D": "$(touch " + str(marker) + ")"}
    assert not marker.exists()


def test_load_env_file_keeps_existing_variables(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("F3_ONE=file\nF3_TWO=file\n", encoding="utf-8")
    monkeypatch.setenv("F3_ONE", "set")
    monkeypatch.delenv("F3_TWO", raising=False)
    assert load_env_file(env) == ["F3_TWO"]
    assert os.environ["F3_ONE"] == "set" and os.environ["F3_TWO"] == "file"
    monkeypatch.delenv("F3_TWO")
    assert load_env_file(tmp_path / "missing") == []


def test_env_file_warning_by_mode(tmp_path):
    env = tmp_path / ".env"
    env.write_text("A=1\n", encoding="utf-8")
    env.chmod(0o644)
    assert "chmod 600" in env_file_warning(env)
    env.chmod(0o600)
    assert env_file_warning(env) is None
    assert env_file_warning(tmp_path / "missing") is None


def test_token_limits_have_defaults_and_can_be_overridden(monkeypatch):
    monkeypatch.delenv("MAX_TOKENS_SKELETON", raising=False)
    get_settings.cache_clear()
    assert get_settings().max_tokens_skeleton == 16000 and get_settings().max_tokens_module == 6000
    monkeypatch.setenv("MAX_TOKENS_SKELETON", "20000")
    get_settings.cache_clear()
    assert get_settings().max_tokens_skeleton == 20000
    get_settings.cache_clear()


import pytest

from app.config import ConfigError


def _settings(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    return get_settings()


def test_invalid_number_names_variable(monkeypatch):
    with pytest.raises(ConfigError) as e:
        _settings(monkeypatch, ASSESSMENT_WORKERS="abc")
    assert "ASSESSMENT_WORKERS" in str(e.value) and "abc" in str(e.value)


@pytest.mark.parametrize("name,value", [
    ("ASSESSMENT_WORKERS", "0"), ("ASSESSMENT_WORKERS", "9"), ("PORT", "70000"), ("PORT", "0"),
    ("LLM_REVIEW_MODEL", "прo"), ("LOG_LEVEL", "loud"), ("LLM_CACHE", "maybe"), ("COPY_WARN", "1.5"),
])
def test_out_of_range_or_unknown_value_is_rejected(monkeypatch, name, value):
    with pytest.raises(ConfigError) as e:
        _settings(monkeypatch, **{name: value})
    assert name in str(e.value)


def test_bool_words_and_empty_value(monkeypatch):
    assert _settings(monkeypatch, LLM_CACHE="yes").cache_enabled
    assert not _settings(monkeypatch, LLM_CACHE="Off").cache_enabled
    assert not _settings(monkeypatch, ASSESSMENT_ATTESTATION="false").attestation_enabled
    assert _settings(monkeypatch, ASSESSMENT_WORKERS="").assessment_workers == 3


def test_inconsistent_pairs_are_rejected(monkeypatch):
    with pytest.raises(ConfigError):
        _settings(monkeypatch, COPY_WARN="0.5", COPY_ERROR="0.3")
    monkeypatch.delenv("COPY_WARN")
    monkeypatch.delenv("COPY_ERROR")
    with pytest.raises(ConfigError):
        _settings(monkeypatch, BASELINE_WEEKS_MIN="10", BASELINE_WEEKS_MAX="4")


def test_new_variables_defaults_and_overrides(monkeypatch):
    for k in ("HOST", "PORT", "LOG_LEVEL", "MAX_REFERENCE_FILES", "MAX_REFERENCE_MB", "MAX_PDF_PAGES",
              "WATCHDOG_PERIOD_S", "WATCHDOG_GRACE_S"):
        monkeypatch.delenv(k, raising=False)
    get_settings.cache_clear()
    s = get_settings()
    assert (s.host, s.port, s.log_level) == ("0.0.0.0", 8000, "info")
    assert (s.max_reference_files, s.max_reference_mb, s.max_pdf_pages) == (5, 10, 200)
    assert (s.watchdog_period_s, s.watchdog_grace_s) == (15, 60)
    assert _settings(monkeypatch, PORT="9000", HOST="127.0.0.1").port == 9000


def test_app_refuses_to_start_with_bad_setting(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from app.api.app import create_app

    get_settings.cache_clear()
    app = create_app(data_dir=tmp_path, client_factory=lambda usage: None)
    monkeypatch.setenv("ASSESSMENT_WORKERS", "abc")
    get_settings.cache_clear()
    with pytest.raises(ConfigError):
        with TestClient(app):
            pass
