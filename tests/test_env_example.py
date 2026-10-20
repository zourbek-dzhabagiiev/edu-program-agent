import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERN = re.compile(r"""(?:environ(?:\.get)?\s*[\[(]|\b_(?:int|float|bool|choice|str)\()\s*["']([A-Z][A-Z0-9_]+)["']""")


def test_every_env_variable_is_documented():
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    documented = set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", example, flags=re.M))
    used = set()
    for path in (ROOT / "backend").rglob("*.py"):
        used |= set(PATTERN.findall(path.read_text(encoding="utf-8")))
    assert used, "не найдено ни одной переменной окружения"
    assert used <= documented, f"нет в .env.example: {sorted(used - documented)}"


def test_only_required_variables_are_active():
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    active = set(re.findall(r"^([A-Z][A-Z0-9_]+)=", example, flags=re.M))
    assert active == {"LLM_BASE_URL", "LLM_API_KEY"}
