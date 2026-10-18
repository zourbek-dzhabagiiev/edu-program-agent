import json
import shutil
from pathlib import Path

import pytest

from app.templates.registry import TEMPLATES_DIR, TemplateError, choose_template, get_template, load_templates
from app.templates.sections import section_status, template_sections

FIXTURE = Path(__file__).parent / "fixtures" / "template_test.json"


def test_builtin_templates_are_loaded():
    t = load_templates()
    assert list(t) == ["dpp_pk", "dop"]
    assert t["dpp_pk"]["requiresProfStandards"] and not t["dop"]["requiresProfStandards"]
    assert len(template_sections("dpp_pk")) == 18 and len(template_sections("dop")) == 14


def test_unknown_template_falls_back_to_professional():
    assert get_template("нет такого")["id"] == "dpp_pk"
    assert get_template(None)["id"] == "dpp_pk"


def test_choose_template_by_keywords():
    assert choose_template("Нужна стажировка для аналитиков") == "dpp_pk"
    assert choose_template("Кружок для школьников") == "dop"
    assert choose_template("Интенсив для стажировки") is None


def test_third_template_works_without_code_changes(tmp_path, monkeypatch):
    for p in TEMPLATES_DIR.glob("*.json"):
        shutil.copy(p, tmp_path / p.name)
    shutil.copy(FIXTURE, tmp_path / "test_tpl.json")
    loaded = load_templates(tmp_path)
    assert list(loaded) == ["dpp_pk", "dop", "test_tpl"]
    monkeypatch.setattr("app.templates.registry._templates", lambda: loaded)
    out = section_status("test_tpl", False)
    assert [(x["number"], x["status"]) for x in out] == [("1", "filled"), ("2", "filled"), ("3", "requisites")]


def test_section_status_for_registered_templates():
    out = section_status("dop", True)
    assert [s["number"] for s in out][:2] == ["1.1", "1.2"]
    assert any(s["status"] == "requisites" for s in out)


def test_broken_template_gives_clear_error(tmp_path):
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    del data["sections"]
    (tmp_path / "broken.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(TemplateError, match="sections"):
        load_templates(tmp_path)


def test_duplicate_section_numbers_are_rejected(tmp_path):
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    data["sections"].append({"number": "1", "title": "Ещё раз", "key": None})
    (tmp_path / "dup.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(TemplateError, match="повторяются"):
        load_templates(tmp_path)
