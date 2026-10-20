from __future__ import annotations

import base64
import hmac
import asyncio
import binascii
import json
import re
import tempfile
import time
import uuid
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from fastapi import Body, Depends, FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request as HttpRequest

from app.selfcheck import check_static_data
from app.config import ROOT, env_file_warning, get_settings
from app.ingest import Reference, ReferenceRejected, UnsupportedReference, extract_text, from_text
from app.llm.catalog import ensure_allowed_base_url, gateway_settings
from app.llm import BudgetExceeded, Deadline, ForbiddenProvider, LLMClient, LLMError, StepTimeout, UsageTracker, client_from_env
from app.api.access import (ACCESS_COOKIE, ACCESS_MAX_AGE, OWNER_COOKIE, OWNER_FILE, OWNER_MAX_AGE, RateLimiter,
                            access_cookie_ok, client_address, is_api_path, is_guarded, is_https, make_access_cookie,
                            new_owner, secret_key, sign, token_ok, unsign, valid_owner)
from app.api.messages import gateway_failure
from app.api.projects import ID_RE, ProjectError, ProjectService
from app.export.archive import build_archive
from app.export.docx import build_from_run
from app.export.lms import FORMATS
from app.export.pptx import build_pptx
from app.logs import install_thread_hook, log
from app.metrics import build_metrics
from app.models import Request, Skeleton
from app.pipeline.assessment import build_assessment
from app.pipeline.lectures import build_lectures, lecture_topics
from app.pipeline.run import run_pipeline
from app.storage.projects import CorruptFile, ProjectStore
from app.textsafe import ascii_token, clean_name, clean_text, xml_safe
from app.validators.competency_map import build_competency_map
from app.validators.report import build_report

ROOT = Path(__file__).resolve().parents[3]

ERROR_CODES = {401: "unauthorized", 404: "not_found", 409: "conflict", 429: "rate_limited"}


def error_body(code: str, message: str, **extra: Any) -> Dict[str, Any]:
    return {"error": code, "message": message, **extra}


def code_for_status(status: int) -> str:
    return ERROR_CODES.get(status, "bad_request" if status < 500 else "internal")


def parse_references(items: List[Any]) -> List[Reference]:
    """Референсы из JSON: {"name", "text"} или {"name", "contentBase64"}. Голая строка это старое поле «только имя»."""
    max_files = get_settings().max_reference_files
    if len(items) > max_files:
        raise ReferenceRejected(413, f"Можно приложить не больше {max_files} файлов.")
    out: List[Reference] = []
    for it in items:
        if isinstance(it, str):
            out.append(Reference(name=clean_name(it, "референс"), kind="", text="", warnings=["Передано только имя файла, содержимое не загружено."]))
            continue
        name = clean_name(str(it.get("name") or ""), "референс") if isinstance(it, dict) else "референс"
        if isinstance(it, dict) and isinstance(it.get("contentBase64"), str):
            try:
                data = base64.b64decode(it["contentBase64"], validate=True)
            except (binascii.Error, ValueError):
                raise UnsupportedReference(f"Файл «{name}»: содержимое не в формате base64.")
            out.append(extract_text(name, data))
        elif isinstance(it, dict) and isinstance(it.get("text"), str):
            out.append(from_text(name, it["text"]))
        else:
            raise UnsupportedReference(f"Референс «{name}»: нужен text или contentBase64.")
    return out


class AnswersBody(BaseModel):
    params: Dict[str, Any] = {}
    answers: Dict[str, str] = {}
    skip: bool = False


class ApproveBody(BaseModel):
    acceptIssues: bool = False


class DecisionBody(BaseModel):
    decision: Optional[str] = None


class PartTarget(BaseModel):
    kind: str
    id: str


class RegenerateBody(BaseModel):
    target: PartTarget
    comment: str = ""


class RevertBody(BaseModel):
    target: PartTarget
    version: int


class KitItemBody(BaseModel):
    target: PartTarget
    action: str
    value: Optional[Dict[str, Any]] = None


class LecturesBody(BaseModel):
    moduleId: str


class RunRequest(BaseModel):
    text: str
    answers: Optional[Dict[str, str]] = None
    references: List[Any] = []  # [{"name", "text"}] или [{"name", "contentBase64"}]
    assessment: bool = False  # заодно собрать тесты и задания (дороже: около 2 ₽ на модуль)
    lectures: bool = False  # заодно планы лекций и слайды первого модуля (нужен assessment: true)


class LoginBody(BaseModel):
    token: str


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

    service = ProjectService(store, make_client, background)
    app.state.service = service

    def fail(status: int, code: str, message: str, **extra: Any) -> JSONResponse:
        return JSONResponse(status_code=status, content=error_body(code, message, **extra))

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
        return fail(500, "corrupt_file", "Файл проекта повреждён. Сообщите команде номер обращения.", requestId=request_id)

    @app.exception_handler(Exception)
    def internal_error(_, e: Exception):
        request_id = uuid.uuid4().hex[:8]
        log.error("Internal error %s: %r", request_id, e, exc_info=e)
        return fail(500, "internal", "Внутренняя ошибка сервиса. Сообщите команде номер обращения.", requestId=request_id)

    settings = get_settings()
    key = secret_key(data_dir, settings.secret_key)
    limiter = RateLimiter(settings.rate_limit_per_hour)
    login_limiter = RateLimiter(20)

    def address(request: HttpRequest) -> str:
        return client_address(request, get_settings().trust_proxy)

    def secure(request: HttpRequest) -> bool:
        return is_https(request, get_settings().trust_proxy)

    def authorized(request: HttpRequest) -> bool:
        token = get_settings().api_token
        return not token or token_ok(request, token) or access_cookie_ok(request.cookies.get(ACCESS_COOKIE), key)

    def check_rate(request: HttpRequest) -> None:
        if not limiter.allow(address(request)):
            raise HTTPException(status_code=429, detail="Слишком много запусков за час, попробуйте позже.")

    def owner_of(request: HttpRequest) -> str:
        return request.state.owner

    def is_visible(pid: str, owner: str) -> bool:
        """Проекты без записи о владельце (созданные до появления cookie) скрыты, если не задано LEGACY_PROJECTS_PUBLIC=1."""
        rec = store.read(pid, OWNER_FILE) if ID_RE.fullmatch(pid) else None
        if rec is None:
            return get_settings().legacy_projects_public
        return rec.get("owner") == owner

    def owned(project_id: str, request: HttpRequest) -> None:
        if not is_visible(project_id, owner_of(request)):
            raise HTTPException(status_code=404, detail="Проект не найден")

    @app.middleware("http")
    async def access(request: HttpRequest, call_next):
        path = request.url.path
        raw = request.cookies.get(OWNER_COOKIE)
        signed_owner = unsign(raw, key)
        # переходный режим, убрать после 31.10: cookie прежнего вида (32 hex без подписи) остаётся тем же владельцем
        owner = signed_owner if valid_owner(signed_owner) else (raw if valid_owner(raw) else None)
        reissue = owner is None or signed_owner is None
        request.state.owner = owner or new_owner()
        if is_guarded(path) and not authorized(request):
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

    @app.get("/auth/status")
    def auth_status(request: HttpRequest):
        return {"required": bool(get_settings().api_token), "ok": authorized(request)}

    @app.post("/auth/login")
    def auth_login(body: LoginBody, request: HttpRequest):
        token = get_settings().api_token
        if not token:
            return {"ok": True}
        if not login_limiter.allow(address(request)):
            raise HTTPException(status_code=429, detail="Слишком много попыток входа, попробуйте позже.")
        if not hmac.compare_digest(body.token.encode(), token.encode()):
            return fail(401, "unauthorized", "Ключ не подошёл")
        response = JSONResponse({"ok": True})
        response.set_cookie(ACCESS_COOKIE, make_access_cookie(key), max_age=ACCESS_MAX_AGE, httponly=True,
                            samesite="lax", secure=secure(request), path="/")
        return response

    @app.post("/auth/logout")
    def auth_logout():
        response = JSONResponse({"ok": True})
        response.delete_cookie(ACCESS_COOKIE, path="/")
        return response

    @app.get("/projects")
    def list_projects(request: HttpRequest):
        owner = owner_of(request)
        return [p for p in service.list() if is_visible(p["id"], owner)]

    @app.post("/projects")
    async def create_project(request: HttpRequest):
        """JSON {text, references} или multipart/form-data (text, files)."""
        check_rate(request)
        if request.headers.get("content-type", "").startswith("multipart/form-data"):
            form = await request.form()
            uploads = form.getlist("files")
            max_files = get_settings().max_reference_files
            if len(uploads) > max_files:
                raise ReferenceRejected(413, f"Можно приложить не больше {max_files} файлов.")
            refs = [await run_in_threadpool(extract_text, clean_name(u.filename or ""), await u.read()) for u in uploads]
            text = str(form.get("text") or "")
        else:
            try:
                body = await request.json()
            except ValueError:
                raise HTTPException(status_code=422, detail="Тело запроса не JSON")
            if not isinstance(body, dict) or not isinstance(body.get("text"), str):
                raise HTTPException(status_code=422, detail="Нужно поле text")
            text = body["text"]
            refs = await run_in_threadpool(parse_references, list(body.get("references") or []))
        return await run_in_threadpool(service.create, text, refs, owner_of(request))

    @app.get("/projects/{project_id}", dependencies=[Depends(owned)])
    def get_project(project_id: str):
        return service.get(project_id)

    @app.get("/projects/{project_id}/events", dependencies=[Depends(owned)])
    async def project_events(project_id: str, request: HttpRequest, maxSeconds: int = 600):
        limit = min(600, max(1, maxSeconds))

        async def stream():
            started = time.monotonic()
            last_sent = time.monotonic()
            seen = None
            while time.monotonic() - started < limit:
                if await request.is_disconnected():
                    return
                try:
                    project = await run_in_threadpool(service.get, project_id)
                except ProjectError as e:
                    yield "event: error\ndata: " + json.dumps({"message": e.message}, ensure_ascii=False) + "\n\n"
                    return
                version = project.get("version", 0)
                if version != seen:
                    seen = version
                    last_sent = time.monotonic()
                    yield "event: project\ndata: " + json.dumps(project, ensure_ascii=False) + "\n\n"
                elif time.monotonic() - last_sent >= 15:
                    last_sent = time.monotonic()
                    yield ": ping\n\n"
                await asyncio.sleep(0.5)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.delete("/projects/{project_id}", status_code=204, dependencies=[Depends(owned)])
    def delete_project(project_id: str):
        service.delete(project_id)
        return Response(status_code=204)

    @app.post("/projects/{project_id}/answers", dependencies=[Depends(owned)])
    def submit_answers(project_id: str, body: AnswersBody):
        return service.submit_answers(project_id, body.params, body.answers, body.skip)

    @app.patch("/projects/{project_id}/skeleton", dependencies=[Depends(owned)])
    def patch_skeleton(project_id: str, skeleton: Dict[str, Any] = Body(...)):
        return service.patch_skeleton(project_id, skeleton)

    @app.post("/projects/{project_id}/skeleton/reset", dependencies=[Depends(owned)])
    def reset_skeleton(project_id: str):
        return service.reset_skeleton(project_id)

    @app.get("/projects/{project_id}/checks", dependencies=[Depends(owned)])
    def get_checks(project_id: str):
        return service.checks(project_id)

    @app.post("/projects/{project_id}/approve", dependencies=[Depends(owned)])
    def approve(project_id: str, body: ApproveBody):
        return service.approve(project_id, body.acceptIssues)

    @app.post("/projects/{project_id}/lectures", dependencies=[Depends(owned)])
    def create_lectures(project_id: str, body: LecturesBody):
        return service.create_lectures(project_id, body.moduleId)

    @app.get("/projects/{project_id}/lectures", dependencies=[Depends(owned)])
    def get_lectures(project_id: str):
        folder = store.root / project_id
        if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not ((folder / "project.json").is_file() or (folder / "run.json").is_file()):
            raise HTTPException(status_code=404, detail="Проект не найден")
        return store.read_lectures(project_id)

    @app.post("/projects/{project_id}/retry", dependencies=[Depends(owned)])
    def retry(project_id: str):
        return service.retry(project_id)

    @app.get("/projects/{project_id}/kit", dependencies=[Depends(owned)])
    def kit(project_id: str):
        folder = store.root / project_id
        if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not (folder / "run.json").is_file():
            raise HTTPException(status_code=404, detail="Проект не найден")
        return store.read(project_id, "assessment.json")

    @app.post("/projects/{project_id}/regenerate", dependencies=[Depends(owned)])
    def regenerate(project_id: str, body: RegenerateBody):
        return service.regenerate(project_id, body.target.kind, body.target.id, body.comment)

    @app.patch("/projects/{project_id}/kit/item", dependencies=[Depends(owned)])
    def edit_kit_item(project_id: str, body: KitItemBody):
        return service.edit_item(project_id, body.target.kind, body.target.id, body.action, body.value)

    @app.post("/projects/{project_id}/revert", dependencies=[Depends(owned)])
    def revert(project_id: str, body: RevertBody):
        return service.revert(project_id, body.target.kind, body.target.id, body.version)

    @app.post("/projects/{project_id}/finish-check", dependencies=[Depends(owned)])
    def finish_check(project_id: str):
        return service.finish_check(project_id)

    @app.put("/projects/{project_id}/sources/{source_id}/decision", dependencies=[Depends(owned)])
    def source_decision(project_id: str, source_id: str, body: DecisionBody):
        return service.set_source_decision(project_id, source_id, body.decision)

    @app.get("/health")
    def health():
        try:
            root = data_dir / "projects"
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

    @app.post("/run")
    def run(body: RunRequest, request: HttpRequest):
        check_rate(request)
        body.text = clean_text(body.text)
        if not body.text:
            raise HTTPException(status_code=422, detail="Пустой запрос")
        limit = get_settings().max_request_chars
        if len(body.text) > limit:
            raise HTTPException(status_code=413, detail=f"Запрос длиннее {limit} знаков: сократите текст, подробности приложите файлом.")
        refs = parse_references(body.references)
        with service.heavy_slot() if body.assessment else nullcontext():
            return run_full(body, refs, owner_of(request))

    def run_full(body: RunRequest, refs: list, owner: str):
        started = time.time()
        project_id = store.new_id()
        store.write(project_id, OWNER_FILE, {"owner": owner})
        client = make_client(project_id)
        st = get_settings()
        limit = st.step_timeout_intake + st.step_timeout_skeleton + (st.step_timeout_kit if body.assessment else 0)
        limit += st.step_timeout_lectures if body.assessment and body.lectures else 0
        client.deadline = Deadline(limit, "Прогон")
        result = run_pipeline(client, body.text, body.answers, refs)
        result["projectId"] = project_id
        result["usage"] = client.usage.summary()["total"]
        store.write(project_id, "request.json", {"text": body.text, "answers": body.answers, **result["request"]})
        if result["skeleton"]:
            store.write(project_id, "skeleton.json", result["skeleton"])
        store.write(project_id, "run.json", result)
        store.write_reference_prints(project_id, [r.text for r in refs])
        if body.assessment and result["skeleton"]:
            try:
                result["assessment"] = run_assessment(project_id, result, client)
            except StepTimeout:
                raise
            except LLMError as e:
                log.warning("LLM error in assessment %s: %r", project_id, e)
                result["assessment"] = {"ok": False, "error": str(e)}
            timed_out = bool(result["assessment"].get("timedOut"))
            if body.lectures and not timed_out and result["assessment"].get("modules") is not None:
                result["lectures"] = run_first_lectures(project_id, result, client)
            result["usage"] = client.usage.summary()["total"]
            if timed_out:
                return fail(504, "step_timeout", client.deadline.message(), partial=result)
        kit = result.get("assessment") if (result.get("assessment") or {}).get("modules") is not None else None
        report = (build_report(result, kit, store.read_lectures(project_id), store.read_reference_prints(project_id))
                  if result["skeleton"] else None)
        result["metrics"] = build_metrics(None, report, kit, {**client.usage.summary(), "seconds": time.time() - started})
        return result

    def spending(project_id: str) -> tuple:
        """Проект из интерфейса (project.json) и журнал расхода: исходные данные метрик."""
        usage_path = store.root / project_id / "usage.json"
        return store.read(project_id, "project.json"), (UsageTracker.read_file(usage_path) if usage_path.is_file() else None)

    @app.get("/projects/{project_id}/export/docx", dependencies=[Depends(owned)])
    def export_docx(project_id: str):
        run_path = store.root / project_id / "run.json"
        if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not run_path.is_file():
            raise HTTPException(status_code=404, detail="Проект не найден")
        run_data = json.loads(run_path.read_text(encoding="utf-8"))
        if not run_data.get("skeleton"):
            raise HTTPException(status_code=409, detail="В проекте нет каркаса")
        kit_path = store.root / project_id / "assessment.json"
        kit = json.loads(kit_path.read_text(encoding="utf-8")) if kit_path.is_file() else None
        return Response(
            content=build_from_run(run_data, kit, store.read_lectures(project_id), store.read_reference_prints(project_id), *spending(project_id)),
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="program-{project_id}.docx"'},
        )

    @app.get("/projects/{project_id}/report", dependencies=[Depends(owned)])
    def report(project_id: str):
        folder = store.root / project_id
        if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not (folder / "run.json").is_file():
            raise HTTPException(status_code=404, detail="Проект не найден")
        run_data = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        if not run_data.get("skeleton"):
            raise HTTPException(status_code=409, detail="В проекте нет каркаса")
        kit_path = folder / "assessment.json"
        kit = json.loads(kit_path.read_text(encoding="utf-8")) if kit_path.is_file() else None
        return build_report(run_data, kit, store.read_lectures(project_id), store.read_reference_prints(project_id))

    @app.get("/projects/{project_id}/metrics", dependencies=[Depends(owned)])
    def metrics(project_id: str):
        folder = store.root / project_id
        if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not (folder / "run.json").is_file():
            raise HTTPException(status_code=404, detail="Проект не найден")
        run_data = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        kit_path = folder / "assessment.json"
        kit = json.loads(kit_path.read_text(encoding="utf-8")) if kit_path.is_file() else None
        report = (build_report(run_data, kit, store.read_lectures(project_id), store.read_reference_prints(project_id))
                  if run_data.get("skeleton") else None)
        project, usage = spending(project_id)
        return build_metrics(project, report, kit, usage)

    @app.get("/projects/{project_id}/competency-map", dependencies=[Depends(owned)])
    def competency_map(project_id: str):
        folder = store.root / project_id
        if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not (folder / "run.json").is_file():
            raise HTTPException(status_code=404, detail="Проект не найден")
        run_data = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        if not run_data.get("skeleton"):
            raise HTTPException(status_code=409, detail="В проекте нет каркаса")
        kit_path = folder / "assessment.json"
        kit = json.loads(kit_path.read_text(encoding="utf-8")) if kit_path.is_file() else None
        return build_competency_map(Skeleton.from_dict(run_data["skeleton"]), kit, store.read_lectures(project_id),
                                    (run_data.get("request") or {}).get("profstandardCandidates"))

    @app.get("/projects/{project_id}/export/pptx", dependencies=[Depends(owned)])
    def export_pptx(project_id: str, module: Optional[str] = None):
        folder = store.root / project_id
        if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not (folder / "run.json").is_file():
            raise HTTPException(status_code=404, detail="Проект не найден")
        ready = [r for r in store.read_lectures(project_id) if r.get("lectures")]
        chosen = next((r for r in ready if module is None or r["moduleId"] == module), None)
        if chosen is None:
            raise HTTPException(status_code=404, detail="Лекции этого модуля не созданы: создайте их на экране комплекта")
        run_data = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        data = build_pptx(Skeleton.from_dict(run_data["skeleton"]), Request.from_dict(run_data["request"]), chosen)
        return Response(content=data,
                        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                        headers={"Content-Disposition": f'attachment; filename="{project_id}-{ascii_token(str(chosen["moduleId"]))}.pptx"'})

    @app.get("/projects/{project_id}/export/zip", dependencies=[Depends(owned)])
    def export_zip(project_id: str):
        folder = store.root / project_id
        if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not (folder / "run.json").is_file():
            raise HTTPException(status_code=404, detail="Проект не найден")
        run_data = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        if not run_data.get("skeleton"):
            raise HTTPException(status_code=409, detail="В проекте нет каркаса")
        kit_path = folder / "assessment.json"
        kit = json.loads(kit_path.read_text(encoding="utf-8")) if kit_path.is_file() else None
        data = build_archive(run_data, kit, store.read_lectures(project_id), store.read_reference_prints(project_id), *spending(project_id))
        return Response(content=data, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="program-{project_id}.zip"'})

    @app.get("/projects/{project_id}/export/{fmt}", dependencies=[Depends(owned)])
    def export_tests(project_id: str, fmt: str):
        if fmt == "json":
            folder = store.root / project_id
            if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not (folder / "run.json").is_file():
                raise HTTPException(status_code=404, detail="Проект не найден")
            kit_path = folder / "assessment.json"
            run_data = json.loads((folder / "run.json").read_text(encoding="utf-8"))
            kit = json.loads(kit_path.read_text(encoding="utf-8")) if kit_path.is_file() else None
            lectures = store.read_lectures(project_id)
            cmap = (build_competency_map(Skeleton.from_dict(run_data["skeleton"]), kit, lectures,
                                         (run_data.get("request") or {}).get("profstandardCandidates"))
                    if run_data.get("skeleton") else None)
            report = (build_report(run_data, kit, lectures, store.read_reference_prints(project_id))
                      if run_data.get("skeleton") else None)
            project, usage = spending(project_id)
            return JSONResponse({"run": run_data, "assessment": kit, "lectures": lectures, "competencyMap": cmap,
                                 "metrics": build_metrics(project, report, kit, usage)})
        if fmt not in FORMATS:
            raise HTTPException(status_code=404, detail="Неизвестный формат")
        folder = store.root / project_id
        if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not (folder / "assessment.json").is_file():
            raise HTTPException(status_code=404, detail="Тесты проекта не созданы")
        kit = json.loads((folder / "assessment.json").read_text(encoding="utf-8"))
        run_data = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        titles = {m["id"]: m["title"] for m in (run_data.get("skeleton") or {}).get("modules", [])}
        render, media, name = FORMATS[fmt]
        body = render(xml_safe(kit), xml_safe(titles))
        data = body.encode("utf-8-sig") if fmt == "csv" else body.encode("utf-8")
        return Response(content=data, media_type=f"{media}; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{project_id}-{name}"'})

    def run_first_lectures(project_id: str, run_data: dict, client: LLMClient) -> dict:
        sk = Skeleton.from_dict(run_data["skeleton"])
        first = next((m.id for m in sk.modules if lecture_topics(sk, m.id)), None)
        if first is None:
            return {"ok": False, "errors": ["В каркасе нет тем с лекционными часами"]}
        try:
            res = build_lectures(client, sk, Request.from_dict(run_data["request"]), first)
        except LLMError as e:
            log.warning("LLM error in lectures %s: %r", project_id, e)
            return {"moduleId": first, "ok": False, "lectures": [], "errors": [str(e)]}
        if res["lectures"]:
            with service._lock(project_id):
                store.write(project_id, f"lectures_{first}.json", res)
        return res

    def run_assessment(project_id: str, run_data: dict, client: LLMClient) -> dict:
        kit = build_assessment(client, Skeleton.from_dict(run_data["skeleton"]), Request.from_dict(run_data["request"]))
        with service._lock(project_id):
            store.write(project_id, "assessment.json", kit)
        kit["usage"] = client.usage.summary()["total"]
        return kit

    @app.post("/projects/{project_id}/assessment", dependencies=[Depends(owned)])
    def assessment(project_id: str):
        run_path = store.root / project_id / "run.json"
        if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not run_path.is_file():
            raise HTTPException(status_code=404, detail="Проект не найден")
        run_data = json.loads(run_path.read_text(encoding="utf-8"))
        if not run_data.get("skeleton"):
            raise HTTPException(status_code=409, detail="В проекте нет каркаса")
        if (store.root / project_id / "project.json").is_file():
            raise HTTPException(status_code=409, detail="Тесты и задания этого проекта создаются на экране комплекта")
        key = f"{project_id}#assessment"
        if not service.claim(key):
            raise HTTPException(status_code=409, detail="Тесты и задания уже создаются, дождитесь окончания")
        try:
            with service.heavy_slot():
                client = make_client(project_id, "assessment")
                client.deadline = Deadline(get_settings().step_timeout_kit, "Создание тестов и заданий")
                kit = run_assessment(project_id, run_data, client)
            if kit.get("timedOut"):
                return fail(504, "step_timeout", client.deadline.message(), partial=kit)
            return kit
        finally:
            service.release(key)

    dist = static_dir if static_dir is not None else ROOT / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app


app = create_app()
