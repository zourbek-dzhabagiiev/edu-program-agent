from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.llm import BudgetExceeded, LLMClient, LLMError, UsageTracker, client_from_env
from app.pipeline.run import run_pipeline
from app.storage.projects import ProjectStore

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
            return JSONResponse(status_code=502, content={"error": "llm", "message": str(e)})
        result["projectId"] = project_id
        result["usage"] = client.usage.summary()["total"]
        store.write(project_id, "request.json", {"text": body.text, "answers": body.answers, **result["request"]})
        if result["skeleton"]:
            store.write(project_id, "skeleton.json", result["skeleton"])
        store.write(project_id, "run.json", result)
        return result

    dist = static_dir if static_dir is not None else ROOT / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app


app = create_app()
