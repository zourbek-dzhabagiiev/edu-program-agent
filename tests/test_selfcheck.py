import json
import shutil

import pytest

from app.api.app import create_app
from app.selfcheck import StaticDataError, check_static_data
from app.templates.registry import TEMPLATES_DIR


def test_repository_data_is_valid():
    counts = check_static_data()
    assert counts["templates"] == 2 and counts["profstandards"] > 0 and counts["skills"] >= 6


def test_broken_skill_is_named(tmp_path, monkeypatch):
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "SKILL.md").write_text("без заголовка", encoding="utf-8")
    monkeypatch.setattr("app.skills.loader.SKILLS_DIR", tmp_path)
    with pytest.raises(StaticDataError, match="broken"):
        check_static_data()


def test_app_refuses_to_start_with_broken_template(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    tpl = tmp_path / "templates"
    tpl.mkdir()
    for p in TEMPLATES_DIR.glob("*.json"):
        data = json.loads(p.read_text(encoding="utf-8"))
        if data["id"] == "dop":
            del data["documentNote"]
        (tpl / p.name).write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr("app.templates.registry.TEMPLATES_DIR", tpl)
    app = create_app(tmp_path / "data", lambda usage: None, static_dir=tmp_path / "none", background=False)
    with pytest.raises(StaticDataError, match="documentNote"):
        with TestClient(app):
            pass
