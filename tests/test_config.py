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
