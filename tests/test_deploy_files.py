from __future__ import annotations

import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _read_local(name: str) -> str:
    # часть служебных файлов есть не в каждой копии репозитория
    path = ROOT / name
    if not path.exists():
        pytest.skip(f"{name} нет в этой копии репозитория")
    return path.read_text(encoding="utf-8")


def test_dockerfile_basics():
    text = _read("Dockerfile")
    for needle in ("python:3.10", "USER", "HEALTHCHECK", "app.serve", "VOLUME /app/data"):
        assert needle in text
    assert text.index("chown") < text.index("USER")


def test_dockerignore_excludes_secrets_and_data():
    lines = _read(".dockerignore").split()
    assert ".env" in lines
    assert "data" in lines


def test_systemd_unit_template_has_no_hardcoded_paths():
    text = _read("deploy/hackathon.service.in")
    for needle in ("app.serve", "@PROJECT_DIR@", "@USER@", "@ENV_FILE@", "Restart=always", "NoNewPrivileges=true"):
        assert needle in text
    assert "tochka-sborki" not in text
    assert "--port" not in text
    assert "ProtectHome" not in text
    assert "ProtectSystem" not in text
    assert not (ROOT / "deploy" / "hackathon.service").exists()


def test_install_service_script_is_executable():
    script = ROOT / "scripts" / "install_service.sh"
    assert os.access(script, os.X_OK)
    assert "hackathon.service.in" in script.read_text(encoding="utf-8")


def test_dockerfile_healthcheck_follows_port():
    assert "os.environ.get('PORT'" in _read("Dockerfile")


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
    github = _read_local(".github/workflows/ci.yml")
    for needle in ("scripts/ci.sh backend", "scripts/ci.sh frontend", "scripts/ci.sh docker"):
        assert needle in github


def test_publish_script_keeps_gitea_workflows():
    text = _read_local("scripts/publish_gitea.sh")
    exclude = next(line for line in text.splitlines() if line.startswith("EXCLUDE="))
    assert ".gitea" not in exclude
