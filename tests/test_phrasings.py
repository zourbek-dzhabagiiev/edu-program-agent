import json
from pathlib import Path

import pytest

from app.pipeline.intake import select_template, volumes_in_text

CASES = json.loads((Path(__file__).parent / "fixtures" / "phrasings.json").read_text(encoding="utf-8"))


def test_set_is_big_enough():
    assert len(CASES) >= 20


@pytest.mark.parametrize("case", CASES, ids=[c["text"][:40] for c in CASES])
def test_template_and_volumes(case):
    assert select_template(case["text"], None)[0] == case["template"]
    assert volumes_in_text(case["text"]) == case["volumes"]


@pytest.mark.parametrize("text,expected", [
    ("16 часов, занятия по 2 часа два раза в неделю", [16]),
    ("72 академических часа", [72]),
    ("примерно на месяц", []),
    ("16-часовой курс", [16]),
    ("не больше 4 часов в день, всего 40 ч.", [40]),
    ("72 часа, 72 часа", [72]),
])
def test_volumes_in_text(text, expected):
    assert volumes_in_text(text) == expected


def _parse(text, **reply):
    from app.llm import LLMClient
    from app.pipeline.intake import parse_request
    from fakes import FakeBackend
    from test_pipeline_steps import intake_reply
    return parse_request(LLMClient(FakeBackend([intake_reply(**reply)])), text)


def test_model_volume_contradicting_single_number_in_text_is_replaced():
    req = _parse("Общеразвивающая программа для школьников, 72 часа", volume=36)
    assert req.volume == 72 and req.parse_notes == ["Объём взят из текста запроса: 72 ч."]


def test_missing_model_volume_is_taken_from_text():
    req = _parse("Программа повышения квалификации на 24 часа", volume=None)
    assert req.volume == 24 and len(req.parse_notes) == 1


def test_several_numbers_keep_model_volume_without_note():
    req = _parse("Повышение квалификации, 36 часов, из них 12 часов дистанционно", volume=36)
    assert req.volume == 36 and req.parse_notes == []


def test_matching_volume_has_no_note():
    req = _parse("Повышение квалификации, 36 часов", volume=36)
    assert req.volume == 36 and req.parse_notes == []


def test_parse_notes_roundtrip():
    from app.models import Request
    r = Request(parse_notes=["a"])
    assert Request.from_dict(r.to_dict()).parse_notes == ["a"]


def test_run_reports_note_in_assumptions(tmp_path):
    from test_api import make
    from test_pipeline_steps import draft, intake_reply
    c, _ = make(tmp_path, intake_reply(volume=36, audience="школьники", entryLevel="без опыта", form="очно",
                                       attestation="защита проекта", kindHint="general"), draft())
    body = c.post("/run", json={"text": "Общеразвивающая программа для школьников, 16 часов"}).json()
    notes = [a for a in body["assumptions"] if a["note"].startswith("Объём взят из текста")]
    assert notes and notes[0]["field"] == "volume" and notes[0]["value"] == "16"
    assert body["request"]["volume"] == 16


def test_volume_from_file_is_not_replaced_by_number_in_text():
    from app.ingest.references import extract_text
    from test_references import RIGHT, make_docx
    from app.llm import LLMClient
    from app.pipeline.intake import parse_request
    from fakes import FakeBackend
    from test_pipeline_steps import intake_reply
    backend = FakeBackend([intake_reply(volume=16, fromReference=["volume"])])
    ref = extract_text("a.docx", make_docx(RIGHT))
    req = parse_request(LLMClient(backend), "Программа по Python, аттестация 2 часа", [ref])
    assert req.volume == 16 and req.param_sources == {"volume": "reference"} and req.parse_notes == []


def test_answer_on_volume_drops_note_in_run(tmp_path):
    from test_api import make
    from test_pipeline_steps import draft, intake_reply
    c, _ = make(tmp_path, intake_reply(volume=36), draft())
    body = c.post("/run", json={"text": "Общеразвивающая программа для школьников, 16 часов",
                                "answers": {"volume": "24"}}).json()
    assert body["request"]["volume"] == 24
    assert not any(a["note"].startswith("Объём взят из текста") for a in body["assumptions"])


@pytest.mark.parametrize("text,expected", [
    ("Нужна дополнительная общеразвивающая программа", "В запросе сказано: «общеразвивающая»."),
    ("Стажировка для аналитиков", "В запросе сказано: «Стажировка»."),
    ("ДПП ПК по анализу данных", "В запросе сказано: «ДПП»."),
])
def test_template_reason_shows_whole_word(text, expected):
    assert select_template(text, None)[1] == expected


REQUEST_01 = ("Подготовьте общеразвивающую программу «Первые шаги в Python» для школьников из 8 и 9 классов. "
              "Объем 16 часов. Финал курса: защита мини-проекта. "
              "Добавьте итоговый тест на 10 вопросов, а также слайды для первых двух занятий.")


def test_wishes_lost_by_model_are_taken_from_text():
    from app.pipeline.extras import final_test_size, requirement_status
    req = _parse(REQUEST_01, volume=16, attestation="защита проекта, итоговый тест",
                 extraRequirements=["защита проекта (игра или чат-бот)"])
    assert req.extra_requirements == ["защита проекта (игра или чат-бот)", "итоговый тест на 10 вопросов",
                                      "слайды для первых двух занятий"]
    assert final_test_size(req) == 10
    kinds = [r["note"].split(" ")[0] for r in requirement_status(req, None)]
    assert kinds == ["Учтено", "Итоговый", "Слайды"]


def test_wishes_named_by_model_are_not_duplicated():
    req = _parse("Слайды нужны для модуля про pandas. Итоговый тест из 20 вопросов.",
                 extraRequirements=["слайды для модуля про pandas", "итоговый тест на 20 вопросов"])
    assert req.extra_requirements == ["слайды для модуля про pandas", "итоговый тест на 20 вопросов"]
    req = _parse("Слайды нужны для модуля про pandas.", extraRequirements=[])
    assert req.extra_requirements == ["Слайды нужны для модуля про pandas"]
    assert _parse("Программа на 16 часов, зачёт.", extraRequirements=[]).extra_requirements == []
