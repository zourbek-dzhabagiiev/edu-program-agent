"""Точка входа службы: читает .env как данные (без выполнения), проверяет настройки и запускает uvicorn."""
from __future__ import annotations

import logging
import sys

import uvicorn

from app.config import ROOT, ConfigError, env_file_warning, get_settings, load_env_file
from app.llm.catalog import ensure_allowed_base_url, gateway_settings
from app.llm.errors import ForbiddenProvider, GatewayError


def main() -> None:
    env_path = ROOT / ".env"
    load_env_file(env_path)
    logging.basicConfig(level=logging.INFO)
    log = logging.getLogger("uvicorn.error")
    try:
        settings = get_settings()
        ensure_allowed_base_url(gateway_settings()[0])
    except (ConfigError, ForbiddenProvider, GatewayError) as e:
        log.error("[config] %s", e)
        sys.exit(2)
    warning = env_file_warning(env_path)
    if warning:
        log.warning("[config] %s", warning)
    uvicorn.run("app.api.app:app", host=settings.host, port=settings.port, workers=1, log_level=settings.log_level)


if __name__ == "__main__":
    main()
