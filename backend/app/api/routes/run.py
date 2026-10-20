"""Весь конвейер одним вызовом (POST /run) и тесты с заданиями для проектов, созданных через него."""
from __future__ import annotations

import time
from contextlib import nullcontext
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from starlette.requests import Request as HttpRequest

from app.api.access import OWNER_FILE
from app.api.bundle import load_bundle
from app.api.context import AppContext, check_rate, get_ctx, owned, owner_of
from app.api.errors import fail
from app.api.routes.projects import parse_references
from app.config import get_settings
from app.llm import Deadline, LLMClient, LLMError, StepTimeout
from app.logs import log
from app.metrics import build_metrics
from app.models import Request, Skeleton
from app.pipeline.assessment import build_assessment
from app.pipeline.lectures import build_lectures, lecture_topics
from app.pipeline.run import run_pipeline
from app.textsafe import clean_text
from app.validators.report import build_report

router = APIRouter()


class RunRequest(BaseModel):
    text: str
    answers: Optional[Dict[str, str]] = None
    references: List[Any] = []  # [{"name", "text"}] или [{"name", "contentBase64"}]
    assessment: bool = False  # заодно собрать тесты и задания (дороже: около 2 ₽ на модуль)
    lectures: bool = False  # заодно планы лекций и слайды первого модуля (нужен assessment: true)


@router.post("/run")
def run(body: RunRequest, request: HttpRequest, ctx: AppContext = Depends(get_ctx)):
    check_rate(ctx, request)
    body.text = clean_text(body.text)
    if not body.text:
        raise HTTPException(status_code=422, detail="Пустой запрос")
    limit = get_settings().max_request_chars
    if len(body.text) > limit:
        raise HTTPException(status_code=413, detail=f"Запрос длиннее {limit} знаков: сократите текст, подробности приложите файлом.")
    refs = parse_references(body.references)
    with ctx.service.heavy_slot() if body.assessment else nullcontext():
        return run_full(ctx, body, refs, owner_of(request))


def run_full(ctx: AppContext, body: RunRequest, refs: list, owner: str):
    store = ctx.store
    started = time.time()
    project_id = store.new_id()
    store.write(project_id, OWNER_FILE, {"owner": owner})
    client = ctx.make_client(project_id)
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
            result["assessment"] = run_assessment(ctx, project_id, result, client)
        except StepTimeout:
            raise
        except LLMError as e:
            log.warning("LLM error in assessment %s: %r", project_id, e)
            result["assessment"] = {"ok": False, "error": str(e)}
        timed_out = bool(result["assessment"].get("timedOut"))
        if body.lectures and not timed_out and result["assessment"].get("modules") is not None:
            result["lectures"] = run_first_lectures(ctx, project_id, result, client)
        result["usage"] = client.usage.summary()["total"]
        if timed_out:
            return fail(504, "step_timeout", client.deadline.message(), partial=result)
    kit = result.get("assessment") if (result.get("assessment") or {}).get("modules") is not None else None
    report = (build_report(result, kit, store.read_lectures(project_id), store.read_reference_prints(project_id))
              if result["skeleton"] else None)
    result["metrics"] = build_metrics(None, report, kit, {**client.usage.summary(), "seconds": time.time() - started})
    return result


def run_first_lectures(ctx: AppContext, project_id: str, run_data: dict, client: LLMClient) -> dict:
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
        with ctx.service._lock(project_id):
            ctx.store.write(project_id, f"lectures_{first}.json", res)
    return res


def run_assessment(ctx: AppContext, project_id: str, run_data: dict, client: LLMClient) -> dict:
    kit = build_assessment(client, Skeleton.from_dict(run_data["skeleton"]), Request.from_dict(run_data["request"]))
    with ctx.service._lock(project_id):
        ctx.store.write(project_id, "assessment.json", kit)
    kit["usage"] = client.usage.summary()["total"]
    return kit


@router.post("/projects/{project_id}/assessment", dependencies=[Depends(owned)])
def assessment(project_id: str, ctx: AppContext = Depends(get_ctx)):
    b = load_bundle(ctx, project_id)
    if b.project is not None:
        raise HTTPException(status_code=409, detail="Тесты и задания этого проекта создаются на экране комплекта")
    key = f"{project_id}#assessment"
    if not ctx.service.claim(key):
        raise HTTPException(status_code=409, detail="Тесты и задания уже создаются, дождитесь окончания")
    try:
        with ctx.service.heavy_slot():
            client = ctx.make_client(project_id, "assessment")
            client.deadline = Deadline(get_settings().step_timeout_kit, "Создание тестов и заданий")
            kit = run_assessment(ctx, project_id, b.run, client)
        if kit.get("timedOut"):
            return fail(504, "step_timeout", client.deadline.message(), partial=kit)
        return kit
    finally:
        ctx.service.release(key)
