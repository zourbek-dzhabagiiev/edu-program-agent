"""Данные статичного демо: воспроизводятся скриптом, повторяют документ и проходят проверки бэкенда."""
from __future__ import annotations

import importlib.util
import json
import zipfile
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from pptx import Presentation

from app.export.docx import build_docx
from app.export.pptx import build_pptx
from app.models import Request, Skeleton
from app.pipeline.lectures import lecture_topics
from app.validators import check_for_request
from app.validators.competency_map import build_competency_map
from app.validators.lectures import check_lectures
from app.validators.patch import validate_skeleton_payload

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "frontend/src/demo"
FILES = ROOT / "frontend/public/demo"
REPORT_HEADING = "Приложение. Отчёт автопроверки"

spec = importlib.util.spec_from_file_location("build_demo", ROOT / "scripts/build_demo.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


def _load(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def data():
    return {name: _load(f"{name}.json") for name in ("project", "kit", "lectures", "checks", "generation")}


@pytest.fixture(scope="module")
def request_and_skeleton():
    return demo.parse_document(list(demo.blocks(FILES / demo.DOCX_NAME)))


def test_committed_files_match_script_output():
    for path, body in demo.build().items():
        assert (ROOT / path).read_text(encoding="utf-8") == body, f"{path}: запустите scripts/build_demo.py"


def test_skeleton_passes_backend_checks(data, request_and_skeleton):
    req, _ = request_and_skeleton
    payload = data["project"]["skeleton"]
    assert validate_skeleton_payload(payload) is None
    checks = check_for_request(Skeleton.from_dict(payload), req)
    assert checks.issues == []
    assert checks.to_dict() == data["checks"]
    assert (checks.sum, checks.requested, checks.covered) == (36, 36, 6)
    for module in payload["modules"]:
        assert sum(sum(t["hours"].values()) for t in module["topics"]) == module["plannedHours"]


def test_report_and_competency_map_follow_the_data(data):
    project, kit = data["project"], data["kit"]
    sk = Skeleton.from_dict(project["skeleton"])
    candidates = demo.parse_document(list(demo.blocks(FILES / demo.DOCX_NAME)))[0].profstandard_candidates
    assert project["report"]["competencyMap"] == build_competency_map(sk, kit, data["lectures"], candidates)
    assert kit["uncovered"] == ["З1"]  # модуль 1 в настоящем прогоне не получил тестов
    assert [i["number"] for i in project["report"]["fullReport"]["checklist"]] == list(range(1, 8))
    assert project["report"]["assessmentCoverage"] == {"covered": 5, "total": 6}


def test_rebuilt_document_repeats_the_source(data, request_and_skeleton, tmp_path):
    req, sk = request_and_skeleton
    generation = data["generation"]
    metrics = {"generation": {"calls": 1, "seconds": generation["minutes"] * 60, "rub": generation["rub"],
                              "tokensIn": generation["tokens"], "tokensOut": 0}}
    rebuilt = build_docx(sk, req, data["kit"], data["lectures"], data["project"]["report"]["fullReport"],
                         demo.build_run(req, sk)["references"], metrics)

    def body(source):
        out = []
        for block in demo.blocks(source):
            if isinstance(block, tuple) and block[1] == REPORT_HEADING:
                break
            out.append(block)
        return out

    (tmp_path / "rebuilt.docx").write_bytes(rebuilt)
    assert body(tmp_path / "rebuilt.docx") == body(FILES / demo.DOCX_NAME)


def test_no_organisation_name_or_signatures():
    for path in [*DATA.iterdir(), *FILES.iterdir()]:
        if path.suffix in (".docx", ".pptx", ".zip"):
            with zipfile.ZipFile(path) as z:
                parts = [z.read(n) for n in z.namelist()]
        else:
            parts = [path.read_bytes()]
        for part in parts:
            assert "АЦР".encode("utf-8") not in part, path.name

    items = list(demo.blocks(FILES / demo.DOCX_NAME))
    lines = [b[1] for b in items if isinstance(b, tuple)]
    assert f"Приказ № {demo.EMPTY} от {demo.EMPTY}" in lines
    assert f"Руководитель: {demo.EMPTY}  подпись: {demo.EMPTY}" in lines
    staff = next(b for b in items if isinstance(b, list) and b[0][0] == "ФИО преподавателя")
    assert staff[1:] == [[demo.EMPTY] * 3]


def test_downloads_hold_the_same_questions(data):
    questions = [q for m in data["kit"]["modules"] for q in m["questions"]]
    assert len(ET.parse(FILES / "moodle.xml").findall("question[@type='multichoice']")) == len(questions)
    gift = (FILES / "gift.txt").read_text(encoding="utf-8").splitlines()
    assert sum(line.startswith("::") for line in gift) == len(questions)
    exported = json.loads((FILES / "project.json").read_text(encoding="utf-8"))
    assert exported["assessment"] == data["kit"]
    assert Request.from_dict(exported["run"]["request"]).volume == 36


def test_archive_holds_the_same_files_as_single_downloads(data):
    sk = Skeleton.from_dict(data["project"]["skeleton"])
    same = {"программа.docx": demo.DOCX_NAME, "слайды_m1.pptx": "slides-m1.pptx", "тесты.gift.txt": "gift.txt",
            "тесты.moodle.xml": "moodle.xml", "тесты.csv": "tests.csv", "проект.json": "project.json"}
    with zipfile.ZipFile(FILES / demo.ARCHIVE_NAME) as z:
        assert z.testzip() is None
        assert set(z.namelist()) == {*same, "карта_компетенций.csv", "отчёт_автопроверки.json", "ПРОЧТИ.txt"}
        for inside, single in same.items():
            assert z.read(inside) == (FILES / single).read_bytes(), f"{inside}: запустите scripts/build_demo.py"
        assert json.loads(z.read("отчёт_автопроверки.json")) == data["project"]["report"]["fullReport"]
        readme = z.read("ПРОЧТИ.txt").decode("utf-8")
        listed = readme.split("Что в архиве:\n")[1].split("\n\n")[0].splitlines()
        assert {line[2:].split(":")[0] for line in listed} == set(z.namelist()) - {"ПРОЧТИ.txt"}
    absent = readme.split("Чего в архиве нет:\n")[1].split("\n\n")[0]
    assert f"вопросы и задания модулей: {sk.modules[0].title}" in absent
    assert sk.modules[1].title in absent.split("слайды .pptx")[1]
    assert "метрики.json" in absent


def _slide_texts(source):
    return [[sh.text_frame.text for sh in slide.shapes if sh.has_text_frame] for slide in Presentation(source).slides]


def test_every_lecture_has_slides_that_pass_checks(data):
    sk = Skeleton.from_dict(data["project"]["skeleton"])
    for record in data["lectures"]:
        errors = check_lectures({"lectures": record["lectures"]}, lecture_topics(sk, record["moduleId"]))
        assert [e for e in errors if "слайд" in e] == []
        assert all(l["slides"] and l["checkQuestions"] for l in record["lectures"])
        state = data["project"]["lectures"][record["moduleId"]]
        assert state["slides"] == sum(len(l["slides"]) for l in record["lectures"])


def test_committed_presentations_follow_the_data(request_and_skeleton, data):
    req, sk = request_and_skeleton
    for record in data["lectures"]:
        committed = FILES / demo.pptx_name(record["moduleId"])
        assert _slide_texts(committed) == _slide_texts(BytesIO(build_pptx(sk, req, record))), "запустите scripts/build_demo.py"
