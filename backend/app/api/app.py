from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Callable, Optional

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.requests import Request as HttpRequest

from app.api.access import (OWNER_COOKIE, OWNER_MAX_AGE, RateLimiter, is_api_path, is_guarded, new_owner, secret_key,
                            sign, unsign, valid_owner)
from app.api.context import AppContext, authorized, secure
from app.api.errors import fail, install_error_handlers
from app.api.projects import ProjectService
from app.api.routes import ROUTERS
from app.config import ROOT, env_file_warning, get_settings
from app.llm import LLMClient, UsageTracker, client_from_env
from app.llm.catalog import ensure_allowed_base_url, gateway_settings
from app.logs import install_thread_hook, log
from app.selfcheck import check_static_data
from app.storage.projects import ProjectStore


def create_app(
    data_dir: Optional[Path] = None,
    client_factory: Optional[Callable[[UsageTracker], LLMClient]] = None,
    static_dir: Optional[Path] = None,
    background: bool = True,
) -> FastAPI:
    data_dir = data_dir or get_settings().data_dir
    store = ProjectStore(data_dir / "projects")

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        get_settings()
        install_thread_hook()
        check_static_data()
        if client_factory is None:
            # Боевой режим: служба не стартует без шлюза Cloud.ru (импорт модуля в тестах это не затрагивает)
            ensure_allowed_base_url(gateway_settings()[0])
            warning = env_file_warning(ROOT / ".env")
            if warning:
                log.warning("[config] %s", warning)
        if data_dir.is_dir() and data_dir.stat().st_mode & 0o077:
            log.warning("Папка данных доступна другим пользователям: выполните chmod 700 %s", data_dir)
        yield

    app = FastAPI(title="Агент образовательных программ", lifespan=lifespan)

    def make_client(project_id: str, tag: str = "run") -> LLMClient:
        usage_path = store.dir(project_id) / "usage.json"
        if client_factory:
            return client_factory(UsageTracker(usage_path, tag))
        return client_from_env(data_dir, usage_path, tag)

    settings = get_settings()
    service = ProjectService(store, make_client, background)
    key = secret_key(data_dir, settings.secret_key)
    ctx = AppContext(store=store, service=service, make_client=make_client,
                     limiter=RateLimiter(settings.rate_limit_per_hour), data_dir=data_dir, key=key)
    app.state.service = service
    app.state.ctx = ctx
    install_error_handlers(app)

    @app.middleware("http")
    async def access(request: HttpRequest, call_next):
        path = request.url.path
        raw = request.cookies.get(OWNER_COOKIE)
        signed_owner = unsign(raw, key)
        # переходный режим, убрать после 31.10: cookie прежнего вида (32 hex без подписи) остаётся тем же владельцем
        owner = signed_owner if valid_owner(signed_owner) else (raw if valid_owner(raw) else None)
        reissue = owner is None or signed_owner is None
        request.state.owner = owner or new_owner()
        if is_guarded(path) and not authorized(request, key):
            response = fail(401, "unauthorized", "Нужен ключ доступа: войдите в интерфейс или передайте заголовок Authorization: Bearer <ключ>.")
        else:
            response = await call_next(request)
            if reissue:
                response.set_cookie(OWNER_COOKIE, sign(request.state.owner, key), max_age=OWNER_MAX_AGE, httponly=True,
                                    samesite="lax", secure=secure(request), path="/")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if is_api_path(path) and "Cache-Control" not in response.headers:
            response.headers["Cache-Control"] = "no-store"
        return response

    for router in ROUTERS:
        app.include_router(router)

    dist = static_dir if static_dir is not None else ROOT / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app


app = create_app()
