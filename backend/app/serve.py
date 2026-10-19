"""Точка входа службы: читает .env как данные (без выполнения) и запускает uvicorn на порту 8000."""
from __future__ import annotations

import sys

import uvicorn

from app.config import ROOT, env_file_warning, load_env_file


def main() -> None:
    env_path = ROOT / ".env"
    load_env_file(env_path)
    warning = env_file_warning(env_path)
    if warning:
        print(f"[config] {warning}", file=sys.stderr)
    uvicorn.run("app.api.app:app", host="0.0.0.0", port=8000, workers=1)


if __name__ == "__main__":
    main()
