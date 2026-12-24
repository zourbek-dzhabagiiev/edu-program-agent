#!/usr/bin/env python3
"""Данные статичного демо из настоящего результата агента.

    python scripts/build_demo.py                  пересобрать данные из frontend/public/demo/program.docx
    python scripts/build_demo.py --source a.docx  сначала обновить program.docx из исходного документа

Тексты берутся из документа без правок, всё вычисляемое считает код бэкенда.
Слайдов в документе нет: они лежат в scripts/demo_slides.json."""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, Iterator, List, Tuple

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.api.projects import _params, frontend_report  # noqa: E402
from app.export.archive import LMS_NAMES, competency_map_csv, missing_materials, pack_archive  # noqa: E402
from app.export.lms import FORMATS  # noqa: E402
from app.export.pptx import build_pptx  # noqa: E402
from app.models import Request, Skeleton  # noqa: E402
from app.normative import standards_view  # noqa: E402
from app.pipeline.assessment import assemble_kit  # noqa: E402
from app.pipeline.lectures import lecture_topics  # noqa: E402
from app.pipeline.profstandards import _from_registry  # noqa: E402
from app.pipeline.workprogram import assemble_module  # noqa: E402
from app.templates.registry import all_profstandards, get_template  # noqa: E402
from app.validators import check_for_request  # noqa: E402
from app.validators.competency_map import build_competency_map  # noqa: E402
from app.validators.lectures import check_lectures  # noqa: E402
from app.validators.report import STATUS_ORDER, _summary, build_report  # noqa: E402

PROJECT_ID = "61622e67"
CREATED_AT = int(datetime(2026, 10, 21, tzinfo=timezone.utc).timestamp() * 1000)
EXAMPLE_ID = "ai-teacher"
REFERENCE_NAME = "приложенный пример программы"
REFERENCE_FILE = re.compile(r"Пример_программы_АЦР_[^<>]*?\.docx")
DATA_DIR = Path("frontend/src/demo")
FILES_DIR = Path("frontend/public/demo")
DOCX_NAME = "program.docx"
SLIDES = Path("scripts/demo_slides.json")
ARCHIVE_NAME = "komplekt.zip"
EMPTY = "____________"
KINDS = {"З": "knowledge", "У": "ability", "Н": "skill"}


def sanitize(source: Path, target: Path) -> None:
    """Убирает из документа название организации, остальное не меняет."""
    out = BytesIO()
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            data = src.read(info)
            if info.filename.endswith((".xml", ".rels")):
                data = REFERENCE_FILE.sub(REFERENCE_NAME, data.decode("utf-8")).encode("utf-8")
            if "АЦР".encode("utf-8") in data:
                raise SystemExit(f"В части {info.filename} осталось название организации")
            dst.writestr(info, data)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(out.getvalue())


def blocks(path: Path) -> Iterator[Any]:
    """Абзацы (стиль, текст) и таблицы (списки строк) в порядке документа."""
    doc = Document(str(path))
    for el in doc.element.body.iterchildren():
        if el.tag.endswith("}p"):
            p = Paragraph(el, doc)
            yield p.style.name, p.text
        elif el.tag.endswith("}tbl"):
            yield [[c.text for c in row.cells] for row in Table(el, doc).rows]


def sections(items: List[Any]) -> Dict[str, List[Any]]:
    out: Dict[str, List[Any]] = {"title": []}
    key = "title"
    for b in items:
        if isinstance(b, tuple) and b[0] in ("Heading 1", "Heading 2"):
            key = b[1].split(". ")[0] if b[1][0].isdigit() else b[1]
            out[key] = []
        else:
            out[key].append(b)
    return out


def texts(part: List[Any]) -> List[str]:
    return [b[1] for b in part if isinstance(b, tuple) and b[1]]


def tables(part: List[Any]) -> List[List[List[str]]]:
    return [b for b in part if isinstance(b, list)]


def after(line: str, prefix: str) -> str:
    if not line.startswith(prefix):
        raise ValueError(f"Ожидалась строка «{prefix}…», получена «{line}»")
    return line[len(prefix):].rstrip(".")


def split_ids(cell: str) -> List[str]:
    return [x for x in cell.split(", ") if x]


def example_text() -> str:
    src = (ROOT / "frontend/src/domain/examples.ts").read_text(encoding="utf-8")
    found = re.search(rf"id: '{EXAMPLE_ID}'.*?text:\s*'([^']+)'", src, re.S)
    if not found:
        raise SystemExit(f"В examples.ts нет примера {EXAMPLE_ID}")
    return found.group(1)


def parse_competencies(rows: List[List[str]]) -> List[Dict[str, Any]]:
    out = []
    for name, function, *kinds in rows[1:]:
        cid, title = name.split(". ", 1)
        out.append({"id": cid, "title": title,
                    "outcomeIds": [line.split(". ")[0] for cell in kinds for line in cell.split("\n")],
                    "standard": function.split(" ")[0],
                    "laborFunctions": re.findall(r"([A-Z]/\d\d\.\d) «", function),
                    "laborFunctionNote": "", "provenance": "model", "laborFunctionsSource": "registry"})
    return out


def parse_modules(thematic: List[List[str]], coverage: List[List[str]]) -> List[Dict[str, Any]]:
    outcome_topics = {row[0].split(". ")[0]: split_ids(row[1]) for row in coverage[1:] if not row[0].startswith("ПК-")}
    modules: List[Dict[str, Any]] = []
    number = 0
    for title, total, lec, pr, lab, srs, _ in thematic[1:]:
        if title.startswith("Модуль "):
            modules.append({"id": f"m{len(modules) + 1}", "title": title, "plannedHours": int(total),
                            "topics": [], "provenance": "model"})
        elif title.startswith("    "):
            number += 1
            tid = f"t{number}"
            modules[-1]["topics"].append({
                "id": tid, "title": title.strip(),
                "hours": {"lec": int(lec), "pr": int(pr), "lab": int(lab), "srs": int(srs)},
                "outcomeIds": [o for o, ts in outcome_topics.items() if tid in ts],
                "provenance": "model", "hoursProvenance": "code"})
    return modules


def parse_document(items: List[Any]) -> Tuple[Request, Skeleton]:
    s = sections(items)
    attestation_table = tables(s["2.2"])[0][-2]
    outcomes = [{"id": line.split(". ")[0], "kind": KINDS[line[0]], "text": line.split(". ", 1)[1], "provenance": "model"}
                for style, line in (b for b in s["1.3"] if isinstance(b, tuple)) if style == "List Bullet"]
    audience = texts(s["1.6"])
    wishes = texts(s["Сведения о черновике"])
    start = wishes.index("Пожелания запроса, требующие вашего внимания:") + 1
    end = wishes.index("Разделы, требующие заполнения:")
    skeleton = Skeleton.from_dict({
        "goal": texts(s["1.2"])[0], "goalProvenance": "model", "outcomes": outcomes,
        "competencies": parse_competencies(tables(s["1.5"])[0]),
        "modules": parse_modules(tables(s["2.2"])[0], tables(s["2.5"])[0]),
        "attestation": {"form": attestation_table[6], "hours": int(attestation_table[1]), "provenance": "code"}})
    registry = {r["code"]: r for r in all_profstandards()}
    request = Request(
        topic=next(x for x in texts(s["title"]) if x.startswith("«")).strip("«»"),
        volume=int(re.search(r"(\d+) ч", texts(s["1.8"])[0]).group(1)),
        audience=after(audience[0], "Категория обучающихся: "),
        entry_level=after(audience[1], "Входной уровень: "),
        form=texts(s["1.7"])[0],
        attestation=skeleton.attestation.form,
        extra_requirements=[w.split(": ")[0] for w in wishes[start:end]],
        template="dpp_pk",
        profstandard_candidates=[_from_registry(registry[c.standard]) for c in skeleton.competencies])
    return request, skeleton


def parse_criteria(rows: List[List[str]]) -> List[Dict[str, Any]]:
    return [{"text": text, "points": int(points)} for text, points in rows[1:-1]]


def parse_module_materials(mid: str, part: List[Any]) -> Dict[str, Any]:
    """Материалы одного модуля из приложения: задания, вопросы, исключённые вопросы и пометки проверки."""
    module: Dict[str, Any] = {"moduleId": mid, "questions": [], "tasks": [], "quarantined": [], "errors": []}
    target: Dict[str, Any] = {}
    for b in part:
        if isinstance(b, list):
            target["criteria"] = parse_criteria(b)
            continue
        line = b[1]
        if m := re.match(r"Задание (\S+)\. (.+)", line):
            target = {"id": m[1], "title": m[2], "description": "", "topicIds": []}
            module["tasks"].append(target)
        elif m := re.match(r"Исключено из комплекта проверкой: (\S+)", line):
            # вариантов, результата и сложности исключённого вопроса в документе нет
            target = {"id": m[1], "text": "", "options": [], "outcomeId": "", "difficulty": ""}
            module["quarantined"].append(target)
        elif m := re.match(r"\d+\. (.+)", line, re.S):
            target = {"id": f"{mid}-q{len(module['questions']) + 1}", "text": m[1], "options": []}
            module["questions"].append(target)
        elif m := re.match(r"[A-D]\) (.+)", line, re.S):
            target["options"].append(m[1])
        elif m := re.match(r"Ключ: ([A-D])\. Результат (\S+), сложность: (\w+)\.", line):
            target.update(answer="ABCD".index(m[1]), outcomeId=m[2], difficulty=m[3])
        elif m := re.match(r"\[Причина: (.+) Ключ: ([A-D])\. Верните вопрос, только проверив его сами\.\]", line, re.S):
            target.update(review=m[1], answer="ABCD".index(m[2]))
        elif m := re.match(r"\[Требует проверки методистом: (.+)\]", line, re.S):
            target["review"] = m[1]
        elif m := re.match(r"\[Не устранено проверкой: (.+)\]", line, re.S):
            module["errors"].append(m[1])
        elif line.startswith("Раскрывает результаты: "):
            target["outcomeIds"] = split_ids(line.split(": ", 1)[1])
        elif line.startswith("Материалы, которые подготовит преподаватель: "):
            target["materials"] = line.split(": ", 1)[1]
        elif "answer" not in target and "text" in target and not target["text"]:
            target["text"] = line
        elif target.get("description") == "":
            target["description"] = line
        elif line and line != "Тестовые вопросы":
            raise ValueError(f"Неразобранная строка модуля {mid}: {line}")
    module["reviewed"] = not module["errors"]
    module["flagged"] = sum(1 for x in module["questions"] + module["quarantined"] + module["tasks"] if x.get("review"))
    return module


def parse_appendix(part: List[Any], sk: Skeleton) -> List[Dict[str, Any]]:
    chunks: Dict[str, List[Any]] = {}
    current = None
    for b in part:
        if isinstance(b, tuple) and b[0] == "Heading 3":
            current = b[1]
            chunks[current] = []
        elif current:
            chunks[current].append(b)
    return [parse_module_materials(m.id, chunks[m.title]) for m in sk.modules]


def pptx_name(module_id: str) -> str:
    return f"slides-{module_id}.pptx"


def parse_lectures(part: List[Any], sk: Skeleton, slides: Dict[str, Any]) -> List[Dict[str, Any]]:
    topics = {t.title: t for m in sk.modules for t in m.topics}
    modules = {t.title: m for m in sk.modules for t in m.topics}
    records: Dict[str, Dict[str, Any]] = {}
    lecture: Dict[str, Any] = {}
    collecting = False
    for b in part:
        if isinstance(b, tuple):
            if b[1].startswith("План лекций модуля "):
                collecting = True
            elif collecting and (m := re.match(r"(.+) \((\d+) мин\)$", b[1])):
                topic, module = topics[m[1]], modules[m[1]]
                record = records.setdefault(module.id, {"moduleId": module.id, "moduleTitle": module.title, "lectures": []})
                lecture = {"topicId": topic.id, "title": m[1], "minutes": int(m[2]), "outcomeIds": list(topic.outcome_ids),
                           "plan": [], "slides": [], "checkQuestions": []}
                record["lectures"].append(lecture)
        elif collecting:
            total = lecture["minutes"]
            # долей в документе нет: это минуты этапа в процентах от лекции
            lecture["plan"] = [{"stage": stage, "share": round(int(mins) * 100 / total), "minutes": int(mins), "content": content}
                               for stage, mins, content in b[1:]]
    for record in records.values():
        for item in record["lectures"]:
            item.update(slides.get(record["moduleId"], {}).get(item["topicId"], {}))
        record["errors"] = check_lectures({"lectures": record["lectures"]}, lecture_topics(sk, record["moduleId"]))
        record["ok"] = not record["errors"]
    return list(records.values())


def parse_work_summaries(part: List[Any], sk: Skeleton) -> List[Dict[str, str]]:
    plans = [t for t in tables(part) if t[0] == ["Тема", "Всего, ч", "Содержание"]]
    return [{topic.id: row[2] for topic, row in zip(module.topics, table[1:])} for module, table in zip(sk.modules, plans)]


def parse_literature(part: List[Any]) -> Dict[str, Any]:
    web = []
    for title, url, note in tables(part)[0][1:]:
        checked = re.search(r"\((\d\d\.\d\d\.\d{4})\)", note)
        web.append({"title": title, "url": url, "note": note, "provenance": "model",
                    "status": "confirmed" if note.startswith("Подтверждён") else "unconfirmed",
                    "checkedAt": checked[1] if checked else ""})
    books = []
    for style, line in (b for b in part if isinstance(b, tuple)):
        if style == "List Number":
            text = line.removesuffix(". не подтверждён")
            head, year, publisher = text.rsplit(", ", 2)
            author, title = head.split(", ", 1)
            books.append({"author": author, "title": title, "year": year, "publisher": publisher,
                          "status": "unconfirmed", "note": "Не подтверждён: проверьте наличие издания.", "provenance": "model"})
    return {"web": web, "books": books, "ok": True, "errors": [],
            "confirmed": sum(1 for w in web if w["status"] == "confirmed")}


def build_kit(items: List[Any], req: Request, sk: Skeleton, lectures: List[Dict[str, Any]]) -> Dict[str, Any]:
    s = sections(items)
    modules = parse_appendix(s["Приложение. Оценочные материалы"], sk)
    criteria_table = next(t for t in tables(s["2.5"]) if t[0] == ["Критерий", "Баллы", "Результаты"])
    attestation = {"form": sk.attestation.form, "hours": sk.attestation.hours, "errors": [],
                   "criteria": [{"text": t, "points": int(p), "outcomeIds": split_ids(o)} for t, p, o in criteria_table[1:-1]]}
    kit = assemble_kit(sk, req, modules, attestation)
    by_module = {m["moduleId"]: m for m in modules}
    plans = {r["moduleId"]: r for r in lectures}
    programs = [assemble_module(sk, m, summaries, by_module[m.id], plans.get(m.id), [])
                for m, summaries in zip(sk.modules, parse_work_summaries(s["2.4"], sk))]
    kit["workprograms"] = {"modules": programs, "ok": True}
    kit["literature"] = parse_literature(s["3.2"])
    software = next(t for t in tables(s["3.1"]) if t[0][0] == "Программное обеспечение")
    kit["context"] = {"annotation": texts(s["1.1"])[0],
                      "software": [{"name": n, "purpose": p} for n, p in software[1:]]}
    return kit


def build_run(req: Request, sk: Skeleton) -> Dict[str, Any]:
    # от материалов методиста в документе осталось только имя файла и названный в нём стандарт
    reference = {"name": REFERENCE_NAME, "standards": ["06.015"]}
    return {"projectId": PROJECT_ID, "request": req.to_dict(), "skeleton": sk.to_dict(), "assumptions": [],
            "notes": [], "errors": [], "checks": check_for_request(sk, req).to_dict(), "references": [reference]}


def build_demo_report(run: Dict[str, Any], kit: Dict[str, Any], lectures: List[Dict[str, Any]]) -> Dict[str, Any]:
    report = build_report(run, kit, lectures)
    # пункты о материалах методиста требуют самих файлов, их не сохранилось
    report["checklist"] = [i for i in report["checklist"] if i["number"] not in (8, 9)]
    report["summary"] = _summary(report["checklist"])
    report["verdict"] = max(report["checklist"], key=lambda i: STATUS_ORDER[i["status"]])["status"]
    report.pop("generation")
    return report


def build_project(req: Request, sk: Skeleton, report: Dict[str, Any], kit: Dict[str, Any],
                  lectures: List[Dict[str, Any]], rub: float) -> Dict[str, Any]:
    template = get_template(req.template)
    return {
        "id": PROJECT_ID, "title": req.topic, "createdAt": CREATED_AT, "scenario": "", "requestText": example_text(),
        "references": [], "paramSources": {}, "paramNotes": [], "template": req.template,
        "templateReason": f"Тип программы: {template['title'].lower()}.", "params": _params(req), "constraints": {},
        "questions": [], "answers": {}, "clarifySkipped": False, "skeleton": sk.to_dict(),
        "profstandards": standards_view(sk, req), "knownIssues": [], "stage": "export", "running": False,
        "runningUntil": 0, "nextStage": None, "report": frontend_report(report, kit, sk, req.template),
        "lectures": {r["moduleId"]: {"status": "done", "ok": r["ok"], "topics": len(r["lectures"]),
                                     "slides": sum(len(x["slides"]) for x in r["lectures"])} for r in lectures},
        # разбивки токенов на входные и выходные в документе нет
        "usage": {"tokensIn": None, "tokensOut": None, "rub": rub}, "error": None,
    }


def dump(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def build(root: Path = ROOT) -> Dict[Path, str]:
    """Все текстовые файлы демо: относительный путь и содержимое."""
    items = list(blocks(root / FILES_DIR / DOCX_NAME))
    req, sk = parse_document(items)
    slides = json.loads((root / SLIDES).read_text(encoding="utf-8"))
    lectures = parse_lectures(sections(items)["2.4"], sk, slides)
    kit = build_kit(items, req, sk, lectures)
    run = build_run(req, sk)
    report = build_demo_report(run, kit, lectures)
    draft = texts(sections(items)["Сведения о черновике"])[0]
    minutes, rub, tokens = re.search(r"за (\d+) мин, стоимость генерации ([\d.]+) ₽ \((\d+) токенов", draft).groups()
    competency_map = build_competency_map(sk, kit, lectures, req.profstandard_candidates)

    out = {
        DATA_DIR / "project.json": dump(build_project(req, sk, report, kit, lectures, float(rub))),
        DATA_DIR / "kit.json": dump(kit),
        DATA_DIR / "lectures.json": dump(lectures),
        DATA_DIR / "checks.json": dump(run["checks"]),
        DATA_DIR / "generation.json": dump({"minutes": int(minutes), "rub": float(rub), "tokens": int(tokens)}),
        FILES_DIR / "project.json": dump({"run": run, "assessment": kit, "lectures": lectures, "competencyMap": competency_map}),
    }
    titles = {m.id: m.title for m in sk.modules}
    for render, _media, name in FORMATS.values():
        body = render(kit, titles)
        out[FILES_DIR / name] = "\ufeff" + body if name.endswith(".csv") else body
    return out


def build_zip(root: Path = ROOT) -> bytes:
    """Тот же архив, что отдаёт бэкенд, но из уже записанных файлов демо: они совпадают с отдельными выгрузками."""
    files_dir = root / FILES_DIR
    lectures = json.loads((root / DATA_DIR / "lectures.json").read_text(encoding="utf-8"))
    kit = json.loads((root / DATA_DIR / "kit.json").read_text(encoding="utf-8"))
    report = json.loads((root / DATA_DIR / "project.json").read_text(encoding="utf-8"))["report"]["fullReport"]
    data = json.loads((files_dir / "project.json").read_text(encoding="utf-8"))
    sk = Skeleton.from_dict(data["run"]["skeleton"])

    files = {"программа.docx": (files_dir / DOCX_NAME).read_bytes()}
    for record in lectures:
        files[f"слайды_{record['moduleId']}.pptx"] = (files_dir / pptx_name(record["moduleId"])).read_bytes()
    for fmt, (_render, _media, name) in FORMATS.items():
        files[LMS_NAMES[fmt]] = (files_dir / name).read_bytes()
    files["карта_компетенций.csv"] = competency_map_csv(data["competencyMap"])
    files["проект.json"] = (files_dir / "project.json").read_bytes()
    files["отчёт_автопроверки.json"] = dump(report).encode("utf-8")
    missing = missing_materials(sk, kit, lectures) + ["метрики.json: расход прогона по шагам не сохранился"]
    return pack_archive(files, missing, report)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, help="исходный .docx агента")
    args = parser.parse_args()
    if args.source:
        sanitize(args.source, ROOT / FILES_DIR / DOCX_NAME)
    for path, body in build().items():
        target = ROOT / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
        print(path)
    # .pptx пишется отдельно от build(): это двоичный файл с метками времени, тест сверяет тексты слайдов
    req, sk = parse_document(list(blocks(ROOT / FILES_DIR / DOCX_NAME)))
    for record in json.loads((ROOT / DATA_DIR / "lectures.json").read_text(encoding="utf-8")):
        path = FILES_DIR / pptx_name(record["moduleId"])
        (ROOT / path).write_bytes(build_pptx(sk, req, record))
        print(path)
    (ROOT / FILES_DIR / ARCHIVE_NAME).write_bytes(build_zip())
    print(FILES_DIR / ARCHIVE_NAME)


if __name__ == "__main__":
    main()
