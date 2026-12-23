"""Единый формат ошибок API: {"error", "message"}, у внутренних ошибок ещё requestId."""
from __future__ import annotations

import uuid
from typing import Any, Dict

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.messages import gateway_failure
from app.api.projects import ProjectError
from app.ingest import ReferenceRejected
from app.llm import BudgetExceeded, ForbiddenProvider, LLMError, StepTimeout
from app.logs import log
from app.storage.projects import CorruptFile

ERROR_CODES = {401: "unauthorized", 404: "not_found", 409: "conflict", 429: "rate_limited"}


def error_body(code: str, message: str, **extra: Any) -> Dict[str, Any]:
    return {"error": code, "message": message, **extra}


def code_for_status(status: int) -> str:
    return ERROR_CODES.get(status, "bad_request" if status < 500 else "internal")


def fail(status: int, code: str, message: str, **extra: Any) -> JSONResponse:
    return JSONResponse(status_code=status, content=error_body(code, message, **extra))


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ProjectError)
    def project_error(_, e: ProjectError):
        return fail(e.status, code_for_status(e.status), e.message)

    @app.exception_handler(ReferenceRejected)
    def reference_rejected(_, e: ReferenceRejected):
        return fail(e.status, code_for_status(e.status), e.message)

    @app.exception_handler(StarletteHTTPException)
    def http_error(_, e: StarletteHTTPException):
        return fail(e.status_code, code_for_status(e.status_code), e.detail if isinstance(e.detail, str) else "Запрос не выполнен")

    @app.exception_handler(RequestValidationError)
    def validation_error(_, e: RequestValidationError):
        fields = ", ".join(".".join(str(x) for x in err["loc"][1:]) or "тело запроса" for err in e.errors())
        return fail(422, "bad_request", f"Некорректный запрос: проверьте {fields}.")

    @app.exception_handler(StepTimeout)
    def step_timeout(_, e: StepTimeout):
        return fail(504, "step_timeout", str(e))

    @app.exception_handler(BudgetExceeded)
    def budget_exceeded(_, e: BudgetExceeded):
        return fail(429, "budget_exceeded", str(e))

    @app.exception_handler(ForbiddenProvider)
    def forbidden_provider(_, e: ForbiddenProvider):
        log.error("Forbidden provider: %r", e)
        return fail(500, "forbidden_provider", str(e))

    @app.exception_handler(LLMError)
    def gateway_error(_, e: LLMError):
        request_id = uuid.uuid4().hex[:8]
        return fail(502, "gateway_error", gateway_failure(e, f"api {request_id}"), requestId=request_id)

    @app.exception_handler(CorruptFile)
    def corrupt_file(_, e: CorruptFile):
        request_id = uuid.uuid4().hex[:8]
        log.error("Файл проекта повреждён (обращение %s): %s", request_id, e)
        return fail(500, "corrupt_file", "Файл проекта повреждён. Сохраните номер обращения: по нему ошибку можно найти в журнале.", requestId=request_id)

    @app.exception_handler(Exception)
    def internal_error(_, e: Exception):
        request_id = uuid.uuid4().hex[:8]
        log.error("Internal error %s: %r", request_id, e, exc_info=e)
        return fail(500, "internal", "Внутренняя ошибка сервиса. Сохраните номер обращения: по нему ошибку можно найти в журнале.", requestId=request_id)
