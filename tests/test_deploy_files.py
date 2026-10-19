from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_dockerfile_basics():
    text = _read("Dockerfile")
    for needle in ("python:3.10", "USER", "HEALTHCHECK", "app.serve", "VOLUME /app/data"):
        assert needle in text
    assert text.index("chown") < text.index("USER")


def test_dockerignore_excludes_secrets_and_data():
    lines = _read(".dockerignore").split()
    assert ".env" in lines
    assert "data" in lines


def test_systemd_unit_restarts_and_keeps_home_writable():
    text = _read("deploy/hackathon.service")
    assert "Restart=always" in text
    assert "NoNewPrivileges=true" in text
    assert "ProtectHome" not in text
    assert "ProtectSystem" not in text


def test_compose_and_ci_exist():
    assert "8000:8000" in _read("docker-compose.yml")
    ci = _read(".github/workflows/ci.yml")
    for job in ("backend:", "frontend:", "docker:"):
        assert job in ci


def test_deploy_readme_covers_operations():
    text = _read("deploy/README.md")
    for word in ("Откат", "Резервная копия", "journalctl", "Контейнер"):
        assert word in text
