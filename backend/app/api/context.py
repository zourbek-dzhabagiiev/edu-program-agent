"""Общие объекты приложения для маршрутов: хранилище, сервис проектов, клиент модели, доступ."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import HTTPException
from starlette.requests import Request as HttpRequest

from app.api.access import ACCESS_COOKIE, OWNER_FILE, RateLimiter, access_cookie_ok, client_address, is_https, token_ok
from app.config import get_settings
from app.storage.projects import ProjectStore


@dataclass
class AppContext:
    store: ProjectStore
    service: Any
    make_client: Optional[Callable[..., Any]]
    limiter: Optional[RateLimiter]
    data_dir: Path
    key: bytes = b""
    login_limiter: RateLimiter = field(default_factory=lambda: RateLimiter(20))


def get_ctx(request: HttpRequest) -> AppContext:
    return request.app.state.ctx


def address(request: HttpRequest) -> str:
    return client_address(request, get_settings().trust_proxy)


def secure(request: HttpRequest) -> bool:
    return is_https(request, get_settings().trust_proxy)


def authorized(request: HttpRequest, key: bytes) -> bool:
    token = get_settings().api_token
    return not token or token_ok(request, token) or access_cookie_ok(request.cookies.get(ACCESS_COOKIE), key)


def check_rate(ctx: AppContext, request: HttpRequest) -> None:
    if ctx.limiter is not None and not ctx.limiter.allow(address(request)):
        raise HTTPException(status_code=429, detail="Слишком много запусков за час, попробуйте позже.")


def owner_of(request: HttpRequest) -> str:
    return request.state.owner


def is_visible(ctx: AppContext, pid: str, owner: str) -> bool:
    """Проекты без записи о владельце (созданные до появления cookie) скрыты, если не задано LEGACY_PROJECTS_PUBLIC=1."""
    rec = ctx.store.read(pid, OWNER_FILE) if ctx.store.valid_id(pid) else None
    if rec is None:
        return get_settings().legacy_projects_public
    return rec.get("owner") == owner


def owned(project_id: str, request: HttpRequest) -> None:
    if not is_visible(get_ctx(request), project_id, owner_of(request)):
        raise HTTPException(status_code=404, detail="Проект не найден")
