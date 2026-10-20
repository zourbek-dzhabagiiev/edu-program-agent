"""Проверка данных, без которых служба работать не должна: шаблоны, справочник профстандартов, навыки."""
from __future__ import annotations

from typing import Dict, List

from app.skills import loader
from app.skills.loader import SkillError, parse_skill
from app.templates import registry
from app.templates.registry import ProfStandardError, TemplateError


class StaticDataError(RuntimeError):
    pass


def check_static_data() -> Dict[str, int]:
    """Загружает всё заново, мимо кэшей. Все ошибки собираются в одно исключение."""
    problems: List[str] = []
    counts = {"templates": 0, "profstandards": 0, "skills": 0}
    try:
        counts["templates"] = len(registry.load_templates())
    except TemplateError as e:
        problems.extend(str(e).splitlines())
    try:
        counts["profstandards"] = len(registry.load_profstandards())
    except (ProfStandardError, OSError) as e:
        problems.append(str(e))
    for path in sorted(loader.SKILLS_DIR.glob("*/SKILL.md")):
        name = path.parent.name
        try:
            skill = parse_skill(path.read_text(encoding="utf-8"), f"{name}/SKILL.md")
            if skill.name != name:
                raise SkillError(f"{name}/SKILL.md: name «{skill.name}» не совпадает с папкой")
            counts["skills"] += 1
        except (SkillError, OSError) as e:
            problems.append(str(e))
    if problems:
        raise StaticDataError("Данные программы не прошли проверку:\n" + "\n".join(problems))
    return counts
