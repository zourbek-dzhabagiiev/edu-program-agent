"""Жизненный цикл проекта из интерфейса: создание, уточнения, каркас, утверждение, комплект, правки, удаление."""
from __future__ import annotations

import asyncio
import base64
import binascii
import json
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel
from starlette.requests import Request as HttpRequest

from app.api.context import AppContext, check_rate, get_ctx, is_visible, owned, owner_of
from app.api.projects import ProjectError
from app.config import get_settings
from app.ingest import Reference, ReferenceRejected, UnsupportedReference, extract_text, from_text
from app.textsafe import clean_name

router = APIRouter()
project_router = APIRouter(prefix="/projects/{project_id}", dependencies=[Depends(owned)])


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


@router.get("/projects")
def list_projects(request: HttpRequest, ctx: AppContext = Depends(get_ctx)):
    owner = owner_of(request)
    return [p for p in ctx.service.list() if is_visible(ctx, p["id"], owner)]


@router.post("/projects")
async def create_project(request: HttpRequest, ctx: AppContext = Depends(get_ctx)):
    """JSON {text, references} или multipart/form-data (text, files)."""
    check_rate(ctx, request)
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
    return await run_in_threadpool(ctx.service.create, text, refs, owner_of(request))


@project_router.get("")
def get_project(project_id: str, ctx: AppContext = Depends(get_ctx)):
    return ctx.service.get(project_id)


@project_router.get("/events")
async def project_events(project_id: str, request: HttpRequest, maxSeconds: int = 600, ctx: AppContext = Depends(get_ctx)):
    limit = min(600, max(1, maxSeconds))

    async def stream():
        started = time.monotonic()
        last_sent = time.monotonic()
        seen = None
        while time.monotonic() - started < limit:
            if await request.is_disconnected():
                return
            try:
                project = await run_in_threadpool(ctx.service.get, project_id)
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


@project_router.delete("", status_code=204)
def delete_project(project_id: str, ctx: AppContext = Depends(get_ctx)):
    ctx.service.delete(project_id)
    return Response(status_code=204)


@project_router.post("/answers")
def submit_answers(project_id: str, body: AnswersBody, ctx: AppContext = Depends(get_ctx)):
    return ctx.service.submit_answers(project_id, body.params, body.answers, body.skip)


@project_router.patch("/skeleton")
def patch_skeleton(project_id: str, skeleton: Dict[str, Any] = Body(...), ctx: AppContext = Depends(get_ctx)):
    return ctx.service.patch_skeleton(project_id, skeleton)


@project_router.post("/skeleton/reset")
def reset_skeleton(project_id: str, ctx: AppContext = Depends(get_ctx)):
    return ctx.service.reset_skeleton(project_id)


@project_router.get("/checks")
def get_checks(project_id: str, ctx: AppContext = Depends(get_ctx)):
    return ctx.service.checks(project_id)


@project_router.post("/approve")
def approve(project_id: str, body: ApproveBody, ctx: AppContext = Depends(get_ctx)):
    return ctx.service.approve(project_id, body.acceptIssues)


@project_router.post("/lectures")
def create_lectures(project_id: str, body: LecturesBody, ctx: AppContext = Depends(get_ctx)):
    return ctx.service.create_lectures(project_id, body.moduleId)


@project_router.post("/retry")
def retry(project_id: str, ctx: AppContext = Depends(get_ctx)):
    return ctx.service.retry(project_id)


@project_router.post("/regenerate")
def regenerate(project_id: str, body: RegenerateBody, ctx: AppContext = Depends(get_ctx)):
    return ctx.service.regenerate(project_id, body.target.kind, body.target.id, body.comment)


@project_router.patch("/kit/item")
def edit_kit_item(project_id: str, body: KitItemBody, ctx: AppContext = Depends(get_ctx)):
    return ctx.service.edit_item(project_id, body.target.kind, body.target.id, body.action, body.value)


@project_router.post("/revert")
def revert(project_id: str, body: RevertBody, ctx: AppContext = Depends(get_ctx)):
    return ctx.service.revert(project_id, body.target.kind, body.target.id, body.version)


@project_router.post("/finish-check")
def finish_check(project_id: str, ctx: AppContext = Depends(get_ctx)):
    return ctx.service.finish_check(project_id)


@project_router.put("/sources/{source_id}/decision")
def source_decision(project_id: str, source_id: str, body: DecisionBody, ctx: AppContext = Depends(get_ctx)):
    return ctx.service.set_source_decision(project_id, source_id, body.decision)


router.include_router(project_router)
