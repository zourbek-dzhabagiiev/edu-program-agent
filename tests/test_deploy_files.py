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


def test_dockerfile_builds_frontend_in_node_stage():
    node, python = _read("Dockerfile").split("FROM python:")
    for needle in ("FROM node:", "AS frontend", "npm ci", "npm run build"):
        assert needle in node
    assert "COPY --from=frontend /frontend/dist frontend/dist" in python


def test_dockerignore_excludes_local_frontend_artifacts():
    lines = _read(".dockerignore").split()
    assert "**/node_modules" in lines
    assert "frontend/dist" in lines


def test_dockerignore_excludes_secrets_and_data():
    lines = _read(".dockerignore").split()
    assert ".env" in lines
    assert "data" in lines


def test_systemd_unit_template_has_no_hardcoded_paths():
    text = _read("deploy/agent.service.in")
    for needle in ("app.serve", "@PROJECT_DIR@", "@USER@", "@ENV_FILE@", "Restart=always", "NoNewPrivileges=true"):
        assert needle in text
    assert "tochka-sborki" not in text
    assert "--port" not in text
    assert "ProtectHome" not in text
    assert "ProtectSystem" not in text
    assert not (ROOT / "deploy" / "agent.service").exists()


def test_install_service_script_is_executable():
    script = ROOT / "scripts" / "install_service.sh"
    assert os.access(script, os.X_OK)
    text = script.read_text(encoding="utf-8")
    assert "agent.service.in" in text
    assert "/etc/systemd/system/agent.service" in text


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


def test_ci_workflow_runs_every_check_as_its_own_job():
    text = _read(".github/workflows/ci.yml")
    for needle in ("push:", "pull_request:", 'python-version: "3.10"'):
        assert needle in text
    for name in ("backend", "frontend", "docker"):
        assert f"scripts/ci.sh {name}" in text


def test_pages_workflow_builds_and_publishes_demo():
    text = _read(".github/workflows/pages.yml")
    for needle in (
        'VITE_DEMO: "1"',
        "VITE_REPO_URL: ${{ github.server_url }}/${{ github.repository }}",
        "npm ci",
        "npm run build",
        "path: frontend/dist",
        "actions/upload-pages-artifact@",
        "actions/deploy-pages@",
    ):
        assert needle in text
    assert "secrets." not in text


def test_pages_workflow_publishes_only_after_checks():
    assert "workflow_call:" in _read(".github/workflows/ci.yml")
    jobs = _read(".github/workflows/pages.yml").split("\njobs:\n")[1]
    checks, rest = jobs.split("\n  build:\n")
    build, deploy = rest.split("\n  deploy:\n")
    assert "uses: ./.github/workflows/ci.yml" in checks
    assert "needs: checks" in build
    assert "needs: build" in deploy
    assert "if:" not in jobs
