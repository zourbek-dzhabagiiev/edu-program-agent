from __future__ import annotations

import csv
import json
import zipfile
from io import BytesIO, StringIO
from typing import Any, Dict, List, Optional

from app.export.docx import build_docx
from app.export.lms import FORMATS
from app.export.pptx import build_pptx
from app.metrics import build_metrics
from app.models import Request, Skeleton
from app.textsafe import xml_safe
from app.validators.competency_map import build_competency_map, competency_map_csv_rows
from app.validators.report import build_report

LMS_NAMES = {"gift": "тесты.gift.txt", "moodle-xml": "тесты.moodle.xml", "csv": "тесты.csv"}


def _json_bytes(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


def build_archive(run: Dict[str, Any], kit: Optional[Dict[str, Any]], lectures: List[Dict[str, Any]],
                  reference_prints: List[List[str]], project: Optional[Dict[str, Any]] = None,
                  usage: Optional[Dict[str, Any]] = None) -> bytes:
    run, kit, lectures = xml_safe(run), xml_safe(kit), xml_safe(lectures)
    sk = Skeleton.from_dict(run["skeleton"])
    req = Request.from_dict(run["request"])
    report = build_report(run, kit, lectures, reference_prints)
    metrics = build_metrics(project, report, kit, usage)
    titles = {m.id: m.title for m in sk.modules}

    files: Dict[str, bytes] = {"программа.docx": build_docx(sk, req, kit, lectures, report, run.get("references"), metrics)}
    missing: List[str] = []

    ready = [r for r in lectures if r.get("lectures")]
    for rec in ready:
        files[f"слайды_{rec['moduleId']}.pptx"] = build_pptx(sk, req, rec)
    missing += missing_materials(sk, kit, lectures)

    if kit is not None:
        for fmt, (render, _media, _name) in FORMATS.items():
            text = render(kit, titles)
            files[LMS_NAMES[fmt]] = text.encode("utf-8-sig" if fmt == "csv" else "utf-8")

    cmap = build_competency_map(sk, kit, lectures, (run.get("request") or {}).get("profstandardCandidates"))
    if cmap["competencies"]:
        files["карта_компетенций.csv"] = competency_map_csv(cmap)
    files["проект.json"] = _json_bytes({"run": run, "assessment": kit, "lectures": lectures, "competencyMap": cmap, "metrics": metrics})
    files["отчёт_автопроверки.json"] = _json_bytes(report)
    files["метрики.json"] = _json_bytes(metrics)
    return pack_archive(files, missing, report)


def missing_materials(sk: Skeleton, kit: Optional[Dict[str, Any]], lectures: List[Dict[str, Any]]) -> List[str]:
    missing: List[str] = []
    ready = {r["moduleId"] for r in lectures if r.get("lectures")}
    lacking = [m.title for m in sk.modules if m.id not in ready]
    if not ready:
        missing.append("слайды .pptx: лекции не созданы")
    elif lacking:
        missing.append("слайды .pptx для модулей без лекций: " + "; ".join(lacking))
    if kit is None:
        missing.append("тесты для LMS (GIFT, Moodle XML, CSV): комплект не создан")
    else:
        done = {m["moduleId"] for m in kit["modules"] if m.get("questions") or m.get("tasks")}
        empty = [m.title for m in sk.modules if m.id not in done]
        if empty:
            missing.append("вопросы и задания модулей: " + "; ".join(empty))
    return missing


def competency_map_csv(cmap: Dict[str, Any]) -> bytes:
    buf = StringIO()
    csv.writer(buf, delimiter=";", lineterminator="\n").writerows(competency_map_csv_rows(cmap))
    return buf.getvalue().encode("utf-8-sig")


def pack_archive(files: Dict[str, bytes], missing: List[str], report: Dict[str, Any]) -> bytes:
    files = {**files, "ПРОЧТИ.txt": _readme(sorted(files), missing, report).encode("utf-8")}
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def _readme(names: List[str], missing: List[str], report: Dict[str, Any]) -> str:
    about = {
        "программа.docx": "образовательная программа по шаблону программы (черновик, требует утверждения методистом)",
        "тесты.gift.txt": "тесты для LMS, формат GIFT",
        "тесты.moodle.xml": "тесты для LMS, формат Moodle XML",
        "тесты.csv": "тесты в таблице",
        "карта_компетенций.csv": "карта компетенций: связи с темами, вопросами и заданиями",
        "проект.json": "все данные проекта: запрос, каркас, комплект, лекции",
        "отчёт_автопроверки.json": "отчёт автопроверки: часы, покрытие, источники, полнота разделов",
        "метрики.json": "время и стоимость генерации, ваша работа, качество черновика, оценка экономии часов",
    }
    lines = ["Комплект образовательной программы (черновик агента)", "", "Что в архиве:"]
    for n in names:
        if n == "ПРОЧТИ.txt":
            continue
        lines.append(f"- {n}: " + (about.get(n) or "слайды и планы лекций одного модуля"))
    lines += ["", "Чего в архиве нет:"]
    lines += [f"- {m}" for m in missing] or ["- всё созданное включено"]
    lines += ["", "Что подтвердить методисту:"]
    lines += [f"- {c['text']}" for c in report.get("toConfirm", [])]
    return "\n".join(lines) + "\n"
