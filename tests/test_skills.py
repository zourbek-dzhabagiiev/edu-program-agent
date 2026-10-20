from pathlib import Path

import pytest

from app.skills.checks import CHECKS
from app.skills.loader import SkillError, all_skill_names, load_skill, parse_skill

EXPECTED = {"assessment", "attestation", "context", "intake", "lectures", "literature", "review", "skeleton", "workprogram"}


def test_all_steps_are_skills():
    assert set(all_skill_names()) == EXPECTED


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_skill_is_complete(name):
    skill = load_skill(name)
    assert skill.name == name
    assert skill.meta["description"].startswith("Используй")
    assert skill.meta["model"] in ("pro", "reasoning")
    assert skill.meta["inputs"] and skill.meta["outputs"]
    assert len(skill.body) > 200
    assert all(callable(f) for f in skill.check_functions())


def test_missing_fields_are_reported():
    with pytest.raises(SkillError, match="model"):
        parse_skill("---\nname: x\ndescription: y\ninputs:\n  - a\noutputs:\n  - b\nchecks:\n---\nтело")


def test_missing_header_is_reported():
    with pytest.raises(SkillError):
        parse_skill("просто текст")


HEADER = "---\nname: x\ndescription: y\nmodel: {model}\ninputs:\n  - a\noutputs:\n  - b\nchecks:\n{checks}---\nтело"


def test_unknown_check_is_reported_on_parse():
    with pytest.raises(SkillError, match="nope"):
        parse_skill(HEADER.format(model="pro", checks="  - nope\n"))


def test_dotted_path_is_not_a_check():
    with pytest.raises(SkillError):
        parse_skill(HEADER.format(model="pro", checks="  - os.system\n"))


def test_unknown_model_is_rejected():
    with pytest.raises(SkillError, match="gpt-4o"):
        parse_skill(HEADER.format(model="gpt-4o", checks=""))


@pytest.mark.parametrize("name", ["../skeleton", "Skeleton", "a/b", ""])
def test_bad_skill_name_is_rejected(name):
    with pytest.raises(SkillError, match="Недопустимое имя навыка"):
        load_skill(name)


def test_check_functions_come_from_registry():
    for name in EXPECTED:
        skill = load_skill(name)
        assert skill.check_functions() == [CHECKS[n] for n in skill.meta["checks"]]


def test_no_dynamic_imports_in_backend():
    root = Path(__file__).resolve().parents[1] / "backend" / "app"
    banned = ("importlib", "__import__")
    offenders = [str(p) for p in root.rglob("*.py") if any(b in p.read_text(encoding="utf-8") for b in banned)]
    assert offenders == []


def test_production_app_fails_without_gateway(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app.api.app import create_app

    for var in ("LLM_BASE_URL", "LLM_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr("app.api.app.gateway_settings", lambda: ("https://api.openai.com/v1", "k"))
    with pytest.raises(Exception):
        with TestClient(create_app(data_dir=tmp_path)):
            pass


def test_app_with_client_factory_starts(tmp_path):
    from fastapi.testclient import TestClient

    from app.api.app import create_app

    with TestClient(create_app(data_dir=tmp_path, client_factory=lambda usage: None)) as c:
        assert c.get("/health").status_code == 200
