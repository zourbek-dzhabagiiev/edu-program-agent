from __future__ import annotations

import json
import logging
import os
import re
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

log = logging.getLogger("uvicorn.error")
ROOT = Path(__file__).resolve().parents[3]


class RunRequest(BaseModel):
    text: str
    answers: Optional[Dict[str, str]] = None


def create_app(
    data_dir: Optional[Path] = None,
    client_factory: Optional[Callable[[UsageTracker], LLMClient]] = None,
    static_dir: Optional[Path] = None,
) -> FastAPI:
    data_dir = data_dir or Path(os.environ.get("DATA_DIR", ROOT / "data"))
    store = ProjectStore(data_dir / "projects")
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

    @app.get("/projects/{project_id}/export/{fmt}")
    def export_tests(project_id: str, fmt: str):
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

    @app.post("/projects/{project_id}/assessment")
    def assessment(project_id: str):
        run_path = store.root / project_id / "run.json"
        if not re.fullmatch(r"[0-9a-f]{8}", project_id) or not run_path.is_file():
            raise HTTPException(status_code=404, detail="Проект не найден")
        run_data = json.loads(run_path.read_text(encoding="utf-8"))
        if not run_data.get("skeleton"):
            raise HTTPException(status_code=409, detail="В проекте нет каркаса")
        client = make_client(project_id)
        try:
            kit = build_assessment(client, Skeleton.from_dict(run_data["skeleton"]), Request.from_dict(run_data["request"]))
        except BudgetExceeded as e:
            return JSONResponse(status_code=429, content={"error": "budget", "message": str(e)})
        except LLMError as e:
            log.warning("LLM error in %s: %r", project_id, e)
            return JSONResponse(status_code=502, content={"error": "llm", "message": str(e)})
        store.write(project_id, "assessment.json", kit)
        kit["usage"] = client.usage.summary()["total"]
        return kit

    dist = static_dir if static_dir is not None else ROOT / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app


app = create_app()
