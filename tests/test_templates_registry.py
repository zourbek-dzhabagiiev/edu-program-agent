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
    assert [(x["number"], x["status"]) for x in out][-1] == ("7", "requisites")
    assert len(out) == 7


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


def _fixture():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _problems(tmp_path, mutate):
    data = _fixture()
    mutate(data)
    (tmp_path / "t.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(TemplateError) as e:
        load_templates(tmp_path)
    return str(e.value)


def test_builtin_templates_pass_schema():
    assert [t["id"] for t in load_templates().values()] == ["dpp_pk", "dop"]


@pytest.mark.parametrize("mutate, expected", [
    (lambda d: d.pop("documentNote"), "documentNote"),
    (lambda d: d.update(approvalBlock="true"), "approvalBlock"),
    (lambda d: d.update(requiresProfStandards="false"), "requiresProfStandards"),
    (lambda d: d.update(selectionKeywords="школьник"), "selectionKeywords"),
    (lambda d: d.update(selectionKeywords=["Школьник"]), "нижнем регистре"),
    (lambda d: d["defaults"].pop("audience"), "audience"),
    (lambda d: d["defaults"].update(volume="10"), "volume"),
    (lambda d: d["defaults"].update(volume="много"), "volume"),
    (lambda d: d.update(sections=[s for s in d["sections"] if s["key"] != "plan"]), "plan"),
    (lambda d: d["sections"].append({"number": "8", "title": "Ещё цель", "key": "goal"}), "повторяется"),
    (lambda d: d.update(aprovalBlock=True), "aprovalBlock"),
    (lambda d: d.update(id="Bad Id"), "id"),
    (lambda d: d["sections"][0].update(number="первый"), "number"),
    (lambda d: d.update(default="yes"), "default"),
    (lambda d: d.update(normativeBase={"a": 1}), "normativeBase"),
])
def test_template_schema_violations(tmp_path, mutate, expected):
    assert expected in _problems(tmp_path, mutate)


def test_all_violations_reported_at_once(tmp_path):
    def mutate(d):
        d.pop("documentNote")
        d["approvalBlock"] = "true"
        d["selectionKeywords"] = "школьник"

    text = _problems(tmp_path, mutate)
    assert all(w in text for w in ("documentNote", "approvalBlock", "selectionKeywords"))
    assert len(text.splitlines()) == 3


def _copy_builtin(tmp_path):
    for p in TEMPLATES_DIR.glob("*.json"):
        shutil.copy(p, tmp_path / p.name)


def test_two_default_templates_rejected(tmp_path):
    _copy_builtin(tmp_path)
    data = _fixture()
    data["default"] = True
    (tmp_path / "t.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(TemplateError, match="по умолчанию"):
        load_templates(tmp_path)


def test_no_default_template_rejected(tmp_path):
    for name in ("dop.json",):
        shutil.copy(TEMPLATES_DIR / name, tmp_path / name)
    with pytest.raises(TemplateError, match="по умолчанию"):
        load_templates(tmp_path)


def test_duplicate_kind_hint_rejected(tmp_path):
    _copy_builtin(tmp_path)
    data = _fixture()
    data["kindHint"] = "general"
    (tmp_path / "t.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(TemplateError, match="kindHint"):
        load_templates(tmp_path)


def test_default_template_id_comes_from_data():
    from app.templates.registry import default_template_id

    assert default_template_id() == "dpp_pk"
    assert get_template("нет такого")["id"] == default_template_id()


def test_first_keyword_without_match_is_empty():
    from app.templates.registry import first_keyword

    assert first_keyword(get_template("dop"), "ничего подходящего") == ""
