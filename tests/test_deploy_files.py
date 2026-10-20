from __future__ import annotations

import os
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


def test_compose_exists():
    assert "8000:8000" in _read("docker-compose.yml")


def test_deploy_readme_covers_operations():
    text = _read("deploy/README.md")
    for word in ("Откат", "Резервная копия", "journalctl", "Контейнер"):
        assert word in text


def test_ci_script_is_executable_and_has_all_commands():
    script = ROOT / "scripts" / "ci.sh"
    assert os.access(script, os.X_OK)
    text = script.read_text(encoding="utf-8")
    for name in ("backend)", "frontend)", "docker)", "all)"):
        assert name in text
    assert "scripts/check_data.py" in text


def test_gitea_workflow_uses_ci_script():
    text = _read(".gitea/workflows/ci.yml")
    for needle in ("scripts/ci.sh backend", "scripts/ci.sh frontend", "scripts/ci.sh docker"):
        assert needle in text
    github = _read(".github/workflows/ci.yml")
    for needle in ("scripts/ci.sh backend", "scripts/ci.sh frontend", "scripts/ci.sh docker"):
        assert needle in github


def test_publish_script_keeps_gitea_workflows():
    text = _read("scripts/publish_gitea.sh")
    exclude = next(line for line in text.splitlines() if line.startswith("EXCLUDE="))
    assert ".gitea" not in exclude
