"""Проверяет шаблоны, справочник профстандартов и навыки. Код 0, если всё в порядке; используется в CI."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.selfcheck import StaticDataError, check_static_data  # noqa: E402


def main() -> int:
    try:
        n = check_static_data()
    except StaticDataError as e:
        print(e)
        return 1
    print(f"Шаблоны: {n['templates']}, профстандарты: {n['profstandards']}, навыки: {n['skills']} — проверено")
    return 0


if __name__ == "__main__":
    sys.exit(main())
