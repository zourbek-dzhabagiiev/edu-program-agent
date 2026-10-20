"""Точка входа службы: читает .env как данные (без выполнения) и запускает uvicorn на порту 8000."""
from __future__ import annotations

import logging

import uvicorn

from app.config import ROOT, env_file_warning, load_env_file


def main() -> None:
    env_path = ROOT / ".env"
    load_env_file(env_path)
    warning = env_file_warning(env_path)
    if warning:
        logging.basicConfig(level=logging.INFO)
        logging.getLogger("uvicorn.error").warning("[config] %s", warning)
    uvicorn.run("app.api.app:app", host="0.0.0.0", port=8000, workers=1)


if __name__ == "__main__":
    main()
