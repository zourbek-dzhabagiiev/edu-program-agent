import pytest

from app.skills.loader import SkillError, all_skill_names, load_skill, parse_skill

EXPECTED = {"assessment", "attestation", "intake", "lectures", "literature", "review", "skeleton", "workprogram"}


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


def test_unknown_check_is_reported():
    text = "---\nname: x\ndescription: y\nmodel: pro\ninputs:\n  - a\noutputs:\n  - b\nchecks:\n  - app.validators.skeleton.nope\n---\nтело"
    with pytest.raises(SkillError):
        parse_skill(text).check_functions()
