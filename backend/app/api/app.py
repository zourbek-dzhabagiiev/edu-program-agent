from __future__ import annotations

import json
import logging
import os
import re
import threading
from pathlib import Path
from typing import Callable, Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.llm import BudgetExceeded, LLMClient, LLMError, UsageTracker, client_from_env
from app.export.docx import build_from_run
from app.export.lms import FORMATS
from app.models import Request, Skeleton
from app.pipeline.assessment import build_assessment
from app.pipeline.run import run_pipeline
from app.storage.projects import ProjectStore
from app.validators.report import build_report

log = logging.getLogger("uvicorn.error")
ROOT = Path(__file__).resolve().parents[3]


class RunRequest(BaseModel):
    text: str
    answers: Optional[Dict[str, str]] = None
    assessment: bool = False  # заодно собрать тесты и задания (дороже: около 2 ₽ на модуль)


def create_app(
    data_dir: Optional[Path] = None,
    client_factory: Optional[Callable[[UsageTracker], LLMClient]] = None,
    static_dir: Optional[Path] = None,
) -> FastAPI:
    data_dir = data_dir or Path(os.environ.get("DATA_DIR", ROOT / "data"))
    store = ProjectStore(data_dir / "projects")
    running: set = set()
    running_lock = threading.Lock()
    app = FastAPI(title="Агент образовательных программ")

    def make_client(project_id: str) -> LLMClient:
        usage_path = store.dir(project_id) / "usage.json"
        if client_factory:
            return client_factory(UsageTracker(usage_path))
        return client_from_env(data_dir, usage_path)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/run")
    def run(body: RunRequest):
        if not body.text.strip():
            raise HTTPException(status_code=422, detail="Пустой запрос")
        project_id = store.new_id()
        client = make_client(project_id)
        try:
            result = run_pipeline(client, body.text, body.answers)
        except BudgetExceeded as e:
            return JSONResponse(status_code=429, content={"error": "budget", "message": str(e)})
        except LLMError as e:
            log.warning("LLM error in %s: %r", project_id, e)
            return JSONResponse(status_code=502, content={"error": "llm", "message": str(e)})
        result["projectId"] = project_id
        result["usage"] = client.usage.summary()["total"]
        store.write(project_id, "request.json", {"text": body.text, "answers": body.answers, **result["request"]})
        if result["skeleton"]:
            store.write(project_id, "skeleton.json", result["skeleton"])
        store.write(project_id, "run.json", result)
        if body.assessment and result["skeleton"]:
            try:
                result["assessment"] = run_assessment(project_id, result, client)
            except LLMError as e:
                log.warning("LLM error in assessment %s: %r", project_id, e)
                result["assessment"] = {"ok": False, "error": str(e)}
            result["usage"] = client.usage.summary()["total"]
        return result

    @app.get("/projects/{project_id}/export/docx")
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
            content=build_from_run(run_data, kit),
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="program-{project_id}.docx"'},
        )

    @app.get("/projects/{project_id}/report")
    def report(project_id: str):
        folder = store.root / project_id
        if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not (folder / "run.json").is_file():
            raise HTTPException(status_code=404, detail="Проект не найден")
        run_data = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        if not run_data.get("skeleton"):
            raise HTTPException(status_code=409, detail="В проекте нет каркаса")
        kit_path = folder / "assessment.json"
        kit = json.loads(kit_path.read_text(encoding="utf-8")) if kit_path.is_file() else None
        return build_report(run_data, kit)

    @app.get("/projects/{project_id}/export/{fmt}")
    def export_tests(project_id: str, fmt: str):
        if fmt == "json":
            folder = store.root / project_id
            if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not (folder / "run.json").is_file():
                raise HTTPException(status_code=404, detail="Проект не найден")
            kit_path = folder / "assessment.json"
            return JSONResponse({
                "run": json.loads((folder / "run.json").read_text(encoding="utf-8")),
                "assessment": json.loads(kit_path.read_text(encoding="utf-8")) if kit_path.is_file() else None,
            })
        if fmt not in FORMATS:
            raise HTTPException(status_code=404, detail="Неизвестный формат")
        folder = store.root / project_id
        if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not (folder / "assessment.json").is_file():
            raise HTTPException(status_code=404, detail="Тесты проекта не созданы")
        kit = json.loads((folder / "assessment.json").read_text(encoding="utf-8"))
        run_data = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        titles = {m["id"]: m["title"] for m in (run_data.get("skeleton") or {}).get("modules", [])}
        render, media, name = FORMATS[fmt]
        body = render(kit, titles)
        data = body.encode("utf-8-sig") if fmt == "csv" else body.encode("utf-8")
        return Response(content=data, media_type=f"{media}; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{project_id}-{name}"'})

    def run_assessment(project_id: str, run_data: dict, client: LLMClient) -> dict:
        kit = build_assessment(client, Skeleton.from_dict(run_data["skeleton"]), Request.from_dict(run_data["request"]))
        store.write(project_id, "assessment.json", kit)
        kit["usage"] = client.usage.summary()["total"]
        return kit

    @app.post("/projects/{project_id}/assessment")
    def assessment(project_id: str):
        run_path = store.root / project_id / "run.json"
        if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not run_path.is_file():
            raise HTTPException(status_code=404, detail="Проект не найден")
        run_data = json.loads(run_path.read_text(encoding="utf-8"))
        if not run_data.get("skeleton"):
            raise HTTPException(status_code=409, detail="В проекте нет каркаса")
        with running_lock:
            if project_id in running:
                raise HTTPException(status_code=409, detail="Тесты и задания уже создаются, дождитесь окончания")
            running.add(project_id)
        try:
            return run_assessment(project_id, run_data, make_client(project_id))
        except LLMError as e:
            log.warning("LLM error in %s: %r", project_id, e)
            return JSONResponse(status_code=502, content={"error": "llm", "message": str(e)})
        finally:
            with running_lock:
                running.discard(project_id)

    dist = static_dir if static_dir is not None else ROOT / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app


app = create_app()
