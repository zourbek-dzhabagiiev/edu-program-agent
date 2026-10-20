"""Служебные маршруты: состояние службы и вход по ключу доступа."""
from __future__ import annotations

import hmac
import tempfile

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.requests import Request as HttpRequest

from app.api.access import ACCESS_COOKIE, ACCESS_MAX_AGE, make_access_cookie
from app.api.context import AppContext, address, authorized, get_ctx, secure
from app.api.errors import fail
from app.config import get_settings

router = APIRouter()


class LoginBody(BaseModel):
    token: str


@router.get("/auth/status")
def auth_status(request: HttpRequest, ctx: AppContext = Depends(get_ctx)):
    return {"required": bool(get_settings().api_token), "ok": authorized(request, ctx.key)}


@router.post("/auth/login")
def auth_login(body: LoginBody, request: HttpRequest, ctx: AppContext = Depends(get_ctx)):
    token = get_settings().api_token
    if not token:
        return {"ok": True}
    if not ctx.login_limiter.allow(address(request)):
        raise HTTPException(status_code=429, detail="Слишком много попыток входа, попробуйте позже.")
    if not hmac.compare_digest(body.token.encode(), token.encode()):
        return fail(401, "unauthorized", "Ключ не подошёл")
    response = JSONResponse({"ok": True})
    response.set_cookie(ACCESS_COOKIE, make_access_cookie(ctx.key), max_age=ACCESS_MAX_AGE, httponly=True,
                        samesite="lax", secure=secure(request), path="/")
    return response


@router.post("/auth/logout")
def auth_logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie(ACCESS_COOKIE, path="/")
    return response


@router.get("/health")
def health(ctx: AppContext = Depends(get_ctx)):
    service = ctx.service
    try:
        root = ctx.data_dir / "projects"
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=root):
            pass
        data_state = "ok"
    except OSError:
        data_state = "error"
    if service._watchdog_thread is None:
        watchdog = "off"
    else:
        watchdog = "ok" if service._watchdog_thread.is_alive() else "stopped"
    degraded = data_state == "error" or watchdog == "stopped"
    body = {"status": "degraded" if degraded else "ok", "checks": {"dataDir": data_state, "watchdog": watchdog},
            "watchdogErrors": service.watchdog_errors}
    return JSONResponse(body, status_code=503 if degraded else 200)
