"""Убирает тексты материалов методиста у старых проектов: оставляет отпечатки для проверки копирования.

Запуск из корня репозитория:
  .venv/bin/python scripts/seal_references.py             # data/projects (или DATA_DIR/projects)
  .venv/bin/python scripts/seal_references.py --dry-run   # только показать, что будет удалено
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.storage.files import atomic_write_json  # noqa: E402
from app.storage.projects import ProjectStore  # noqa: E402
from app.validators.originality import FINGERPRINT_VERSION, fingerprint  # noqa: E402


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=None, help="папка проектов (по умолчанию <DATA_DIR>/projects)")
    parser.add_argument("--dry-run", action="store_true", help="ничего не менять, только напечатать")
    args = parser.parse_args(argv)
    root = args.root or get_settings().data_dir / "projects"
    store = ProjectStore(root)
    projects = removed = 0
    for refs in sorted(root.glob("*/references")):
        texts = sorted(refs.glob("*.txt"))
        if not texts:
            continue
        pid = refs.parent.name
        projects += 1
        removed += len(texts)
        if args.dry_run:
            print(f"{pid}: будет удалено текстов {len(texts)}")
            continue
        for txt in texts:
            number = txt.name.split(".")[0]
            atomic_write_json(refs / f"{number}.fp.json",
                              {"version": FINGERPRINT_VERSION, "shingles": fingerprint(txt.read_text(encoding="utf-8"))})
        store.delete_reference_texts(pid)
        meta_path = refs.parent / "references.json"
        if meta_path.is_file():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            atomic_write_json(meta_path, [{**m, "textStored": False} for m in meta])
    prefix = "Без изменений (--dry-run). " if args.dry_run else ""
    print(f"{prefix}Проектов: {projects}, удалено текстов: {removed}")


if __name__ == "__main__":
    main()
