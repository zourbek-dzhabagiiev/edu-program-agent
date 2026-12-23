"""Выгрузка черновика программы в .docx по разделам шаблона программы (приложение A спецификации).
Заполняется только то, что есть в каркасе и запросе. Остальные разделы остаются с явной пометкой.
Реквизиты, ФИО и подписи не заполняются."""
from __future__ import annotations

from io import BytesIO
from typing import Any, Dict, List, Optional

from docx import Document
from docx.shared import Pt

from app.metrics import build_metrics
from app.models import Request, Skeleton
from app.templates.registry import default_template_id
from app.textsafe import xml_safe
from app.validators.report import build_report

from .context import DocContext
from .parts import write_appendices, write_draft_notes, write_report_appendix, write_title
from .sections import write_sections


def build_docx(sk: Skeleton, req: Request, kit: Optional[Dict[str, Any]] = None,
               lectures: Optional[List[Dict[str, Any]]] = None, report: Optional[Dict[str, Any]] = None,
               references: Optional[List[Dict[str, Any]]] = None, metrics: Optional[Dict[str, Any]] = None) -> bytes:
    sk, req = Skeleton.from_dict(xml_safe(sk.to_dict())), Request.from_dict(xml_safe(req.to_dict()))
    kit, lectures, report, references, metrics = (xml_safe(x) for x in (kit, lectures, report, references, metrics))
    doc = Document()
    doc.styles["Normal"].font.name = "Times New Roman"
    doc.styles["Normal"].font.size = Pt(12)
    ctx = DocContext(doc, sk, req, req.template or default_template_id(), kit, lectures, report, references, metrics)
    write_title(ctx)
    missing = write_sections(ctx)
    write_appendices(ctx)
    write_draft_notes(ctx, missing)
    write_report_appendix(ctx)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_from_run(run: Dict[str, Any], kit: Optional[Dict[str, Any]] = None, lectures: Optional[List[Dict[str, Any]]] = None,
                   reference_prints: Optional[List[List[str]]] = None, project: Optional[Dict[str, Any]] = None,
                   usage: Optional[Dict[str, Any]] = None) -> bytes:
    run, kit, lectures = xml_safe(run), xml_safe(kit), xml_safe(lectures)
    report = build_report(run, kit, lectures, reference_prints)
    metrics = build_metrics(project, report, kit, usage)
    return build_docx(Skeleton.from_dict(run["skeleton"]), Request.from_dict(run["request"]), kit, lectures, report, run.get("references"), metrics)
