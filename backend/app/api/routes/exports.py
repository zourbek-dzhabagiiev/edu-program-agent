"""Чтение готовых частей проекта и выгрузки: комплект, лекции, отчёт, метрики, карта компетенций, файлы."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse, Response

from app.api.bundle import load_bundle
from app.api.context import AppContext, get_ctx, owned
from app.export.archive import build_archive
from app.export.docx import build_from_run
from app.export.lms import FORMATS
from app.export.pptx import build_pptx
from app.models import Request, Skeleton
from app.textsafe import ascii_token, xml_safe

router = APIRouter(prefix="/projects/{project_id}", dependencies=[Depends(owned)])

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def attachment(data: bytes, media: str, filename: str) -> Response:
    return Response(content=data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/lectures")
def get_lectures(project_id: str, ctx: AppContext = Depends(get_ctx)):
    # проект из интерфейса получает run.json только после каркаса, а список лекций (пустой) нужен и раньше
    folder = ctx.store.root / project_id
    if not ctx.store.valid_id(project_id) or not ((folder / "project.json").is_file() or (folder / "run.json").is_file()):
        raise HTTPException(status_code=404, detail="Проект не найден")
    return ctx.store.read_lectures(project_id)


@router.get("/kit")
def kit(project_id: str, ctx: AppContext = Depends(get_ctx)):
    return load_bundle(ctx, project_id, need_skeleton=False).kit


@router.get("/export/docx")
def export_docx(project_id: str, ctx: AppContext = Depends(get_ctx)):
    b = load_bundle(ctx, project_id)
    data = build_from_run(b.run, b.kit, b.lectures, b.reference_prints, b.project, b.usage)
    return attachment(data, DOCX, f"program-{project_id}.docx")


@router.get("/report")
def report(project_id: str, ctx: AppContext = Depends(get_ctx)):
    return load_bundle(ctx, project_id).report()


@router.get("/metrics")
def metrics(project_id: str, ctx: AppContext = Depends(get_ctx)):
    return load_bundle(ctx, project_id, need_skeleton=False).metrics()


@router.get("/competency-map")
def competency_map(project_id: str, ctx: AppContext = Depends(get_ctx)):
    return load_bundle(ctx, project_id).competency_map()


@router.get("/export/pptx")
def export_pptx(project_id: str, module: Optional[str] = None, ctx: AppContext = Depends(get_ctx)):
    b = load_bundle(ctx, project_id, need_skeleton=False)
    ready = [r for r in b.lectures if r.get("lectures")]
    chosen = next((r for r in ready if module is None or r["moduleId"] == module), None)
    if chosen is None:
        raise HTTPException(status_code=404, detail="Лекции этого модуля не созданы: создайте их на экране комплекта")
    data = build_pptx(Skeleton.from_dict(b.run["skeleton"]), Request.from_dict(b.run["request"]), chosen)
    return attachment(data, PPTX, f'{project_id}-{ascii_token(str(chosen["moduleId"]))}.pptx')


@router.get("/export/zip")
def export_zip(project_id: str, ctx: AppContext = Depends(get_ctx)):
    b = load_bundle(ctx, project_id)
    data = build_archive(b.run, b.kit, b.lectures, b.reference_prints, b.project, b.usage)
    return attachment(data, "application/zip", f"program-{project_id}.zip")


@router.get("/export/{fmt}")
def export_tests(project_id: str, fmt: str, ctx: AppContext = Depends(get_ctx)):
    if fmt == "json":
        b = load_bundle(ctx, project_id, need_skeleton=False)
        return JSONResponse({"run": b.run, "assessment": b.kit, "lectures": b.lectures,
                             "competencyMap": b.competency_map(), "metrics": b.metrics()})
    if fmt not in FORMATS:
        raise HTTPException(status_code=404, detail="Неизвестный формат")
    kit_data = ctx.store.read(project_id, "assessment.json") if ctx.store.valid_id(project_id) else None
    if kit_data is None:
        raise HTTPException(status_code=404, detail="Тесты проекта не созданы")
    run_data = ctx.store.read(project_id, "run.json") or {}
    titles = {m["id"]: m["title"] for m in (run_data.get("skeleton") or {}).get("modules", [])}
    render, media, name = FORMATS[fmt]
    body = render(xml_safe(kit_data), xml_safe(titles))
    data = body.encode("utf-8-sig") if fmt == "csv" else body.encode("utf-8")
    return attachment(data, f"{media}; charset=utf-8", f"{project_id}-{name}")
