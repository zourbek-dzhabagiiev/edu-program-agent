import copy
import json
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from docx import Document

from app.export.docx import build_docx
from app.ingest.references import extract_text, from_text, labor_functions, standard_info
from app.llm import LLMClient
from app.models import Request, Skeleton
from app.normative import normative_items
from app.pipeline.profstandards import NOT_FOUND_NOTE, NO_FUNCTION_NOTE, candidates_block, select_candidates, verify_competencies
from app.pipeline.skeleton import build_skeleton
from app.provenance import apply_methodist_edits
from app.templates.registry import ProfStandardError, all_profstandards, is_valid_on, load_profstandards, load_templates
from app.validators.competency_map import build_competency_map, competency_map_csv_rows
from app.validators.report import build_report
from fakes import FakeBackend
from test_pipeline_steps import draft

LOCAL = Path(__file__).parent / "fixtures_local"
DAY = date(2026, 10, 19)


def doc_text(data):
    d = Document(BytesIO(data))
    return "\n".join(p.text for p in d.paragraphs) + "\n" + "\n".join(c.text for t in d.tables for r in t.rows for c in r.cells)


def dpp(topic="Анализ данных на Python", **kw):
    return Request(topic=topic, volume=16, template="dpp_pk", **kw)


# ---- справочник ---------------------------------------------------------------------------------------------

def test_registry_records_have_source_date_and_unique_function_codes():
    records = load_profstandards()
    assert len(records) >= 15
    for r in records:
        assert r["source"].startswith("http") and r["checkedAt"] and r["checkedBy"]
        codes = [f["code"] for f in r["laborFunctions"]]
        assert len(codes) == len(set(codes)) and codes


@pytest.mark.parametrize("missing", ["source", "checkedAt"])
def test_registry_record_without_source_or_checked_at_is_rejected(tmp_path, missing):
    data = {"standards": [copy.deepcopy(all_profstandards()[0])]}
    del data["standards"][0][missing]
    path = tmp_path / "ps.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ProfStandardError, match=missing):
        load_profstandards(path)


def test_registry_bad_function_code_is_rejected(tmp_path):
    data = {"standards": [copy.deepcopy(all_profstandards()[0])]}
    data["standards"][0]["laborFunctions"][0]["code"] = "Z-1"
    path = tmp_path / "ps.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ProfStandardError, match="трудовая функция"):
        load_profstandards(path)


def test_reference_folder_does_not_break_template_loading():
    assert list(load_templates()) == ["dpp_pk", "dop"]


def test_web_standard_has_two_editions_valid_on_different_dates():
    web = [r for r in all_profstandards() if r["code"] == "06.035"]
    assert len(web) == 2
    on = lambda d: [r["order"] for r in web if is_valid_on(r, d)]
    assert "44н" in on(date(2026, 10, 19))[0] and len(on(date(2026, 10, 19))) == 1
    assert "44н" in on(date(2027, 2, 28))[0]
    assert "350н" in on(date(2027, 3, 1))[0] and len(on(date(2027, 3, 1))) == 1


# ---- разбор трудовых функций ---------------------------------------------------------------------------------

DOCX_STYLE = """ПРОФЕССИОНАЛЬНЫЙ СТАНДАРТ
Тестовый стандарт (учебный образец)
Регистрационный номер
Образование | | 99.001
А | Первая обобщённая функция | 6 | Первая функция | А/01.6 | 6
В | Вторая обобщённая функция | 7 | Вторая функция | В/02.7 | 7
Наименование | Первая функция | Код | А/01.6 | Уровень квалификации | 6
Наименование | Вторая функция | Код | В/02.7 | Уровень квалификации | 7
"""

PDF_STYLE = """ПРОФЕССИОНАЛЬНЫЙ СТАНДАРТ
Тестовый стандарт (учебный образец)
99.001
6 Общая функция. Обучение A/01.6 6
Наименование Вторая функция, название которой
перенесено на следующую строку Код B/02.7 Уровеньквалификации 7
"""


def test_labor_functions_from_docx_text_converts_cyrillic_codes():
    found = labor_functions(DOCX_STYLE)
    assert [(f["code"], f["title"], f["otf"]) for f in found] == [("A/01.6", "Первая функция", "A"), ("B/02.7", "Вторая функция", "B")]
    assert standard_info(DOCX_STYLE) == {"code": "99.001", "title": "Тестовый стандарт (учебный образец)"}


def test_labor_functions_from_pdf_text_with_wrapped_name_and_map_line_fallback():
    found = {f["code"]: f["title"] for f in labor_functions(PDF_STYLE)}
    assert found["B/02.7"] == "Вторая функция, название которой перенесено на следующую строку"
    assert found["A/01.6"] == "Общая функция. Обучение"


def test_text_without_functions_gives_nothing():
    assert labor_functions("Программа курса на 72 часа, профстандарт 06.015") == []
    ref = from_text("a.txt", "Программа курса, профстандарт 06.015")
    assert ref.labor_functions == [] and "laborFunctions" not in ref.to_meta()


def test_reference_meta_carries_standard_and_functions():
    ref = from_text("st.txt", DOCX_STYLE)
    meta = ref.to_meta()
    assert meta["standardCode"] == "99.001" and [f["code"] for f in meta["laborFunctions"]] == ["A/01.6", "B/02.7"]


def test_functions_without_standard_code_warn():
    ref = from_text("st.txt", "Наименование | Функция | Код | A/01.6 | Уровень | 6")
    assert ref.labor_functions and ref.standard_code == "" and any("код профстандарта не определён" in w for w in ref.warnings)


@pytest.mark.parametrize("name", ["pedagog_544n.docx", "pedagog_544n.pdf"])
def test_real_pedagog_standard_file(name):
    path = LOCAL / name
    if not path.is_file():
        pytest.skip("настоящий файл стандарта лежит только у разработчика (tests/fixtures_local)")
    ref = extract_text(name, path.read_bytes())
    assert ref.standard_code == "01.001"
    assert [f["code"] for f in ref.labor_functions] == ["A/01.6", "A/02.6", "A/03.6", "B/01.5", "B/02.6", "B/03.6", "B/04.6", "B/05.6"]
    assert ref.labor_functions[0]["title"] == "Общепедагогическая функция. Обучение"


# ---- выбор кандидатов -----------------------------------------------------------------------------------------

def test_dop_template_gets_no_candidates():
    req = Request(topic="Python для школьников", volume=16, template="dop")
    assert select_candidates(req, [], DAY) == [] and candidates_block([]) == ""


def test_candidates_by_keywords_from_registry():
    got = select_candidates(dpp("Большие данные и машинное обучение"), [], DAY)
    assert got and got[0]["code"] == "06.042" and got[0]["source"] == "registry" and len(got) <= 3
    assert all(c["functions"] for c in got)


def test_no_keyword_match_gives_no_candidates():
    assert select_candidates(dpp("Кулинарное искусство"), [], DAY) == []


def test_candidate_edition_depends_on_date():
    before = select_candidates(dpp("Разработка веб-сайтов"), [], date(2026, 10, 19))
    after = select_candidates(dpp("Разработка веб-сайтов"), [], date(2027, 3, 1))
    web = lambda cands: [c["order"] for c in cands if c["code"] == "06.035"]
    assert web(before) and "44н" in web(before)[0] and web(after) and "350н" in web(after)[0]


def test_attached_standard_gives_candidates_only_from_file():
    ref = from_text("st.txt", DOCX_STYLE)
    got = select_candidates(dpp("Большие данные"), [ref], DAY)
    assert [c["code"] for c in got] == ["99.001"] and got[0]["source"] == "reference" and got[0]["fileName"] == "st.txt"
    again = select_candidates(dpp("Большие данные"), [ref.to_meta()], DAY)
    assert again == got


def test_block_lists_codes_and_titles():
    got = select_candidates(dpp("Большие данные"), [], DAY)
    block = candidates_block(got)
    assert "не придумывай" in block and got[0]["functions"][0]["code"] in block and got[0]["functions"][0]["title"] in block


# ---- шаг каркаса и проверка кодов -----------------------------------------------------------------------------

def draft_with(standard, functions):
    d = json.loads(draft())
    d["competencies"][0].update({"standard": standard, "laborFunctions": functions})
    return json.dumps(d, ensure_ascii=False)


def test_competency_keeps_at_most_four_functions_closest_by_title():
    req = request_with_candidates()
    cand = req.profstandard_candidates[0]
    funcs = cand["functions"][:10]
    d = json.loads(draft_with(cand["code"], [f["code"] for f in funcs]))
    d["competencies"][0]["title"] = funcs[6]["title"] + " " + funcs[8]["title"]
    res = build_skeleton(LLMClient(FakeBackend([json.dumps(d, ensure_ascii=False)])), req)
    kept = res.value.competencies[0].labor_functions
    assert len(kept) <= 4 and funcs[6]["code"] in kept and funcs[8]["code"] in kept
    assert any("самые близкие по названию" in n for n in res.notes)


def test_too_many_functions_without_title_match_are_cleared():
    req = request_with_candidates()
    cand = req.profstandard_candidates[0]
    d = json.loads(draft_with(cand["code"], [f["code"] for f in cand["functions"][:8]]))
    d["competencies"][0]["title"] = "Кулинарное искусство"
    res = build_skeleton(LLMClient(FakeBackend([json.dumps(d, ensure_ascii=False)])), req)
    assert res.value.competencies[0].labor_functions == [] and res.value.competencies[0].standard == ""


def request_with_candidates(topic="Большие данные и машинное обучение", references=None):
    req = dpp(topic)
    req.profstandard_candidates = select_candidates(req, references or [], DAY)
    return req


def test_skeleton_prompt_has_block_only_when_candidates_exist():
    backend = FakeBackend([draft()])
    req = request_with_candidates()
    build_skeleton(LLMClient(backend), req)
    assert "Профстандарты и трудовые функции" in backend.calls[0]["messages"][-1]["content"]
    backend = FakeBackend([draft()])
    build_skeleton(LLMClient(backend), dpp("Кулинарное искусство"))
    assert "Профстандарты и трудовые функции" not in backend.calls[0]["messages"][-1]["content"]


def test_code_from_list_is_kept_and_invented_code_removed_with_note():
    req = request_with_candidates()
    cand = req.profstandard_candidates[0]
    real = cand["functions"][0]["code"]
    res = build_skeleton(LLMClient(FakeBackend([draft_with(cand["code"], [real, "Z/99.9"])])), req)
    c = res.value.competencies[0]
    assert c.standard == cand["code"] and c.labor_functions == [real] and c.labor_functions_source == "registry"
    assert any("Z/99.9" in n and "отсутствует в справочнике" in n for n in res.notes)


def test_function_of_another_standard_is_removed():
    req = request_with_candidates()
    cand = req.profstandard_candidates[0]
    other = next(f["code"] for f in req.profstandard_candidates[1].get("functions", [])
                 if f["code"] not in {x["code"] for x in cand["functions"]}) if len(req.profstandard_candidates) > 1 else None
    if other is None:  # у выбранного стандарта нет «чужого» кода: берём код из заведомо другого стандарта справочника
        other = next(f["code"] for r in all_profstandards() if r["code"] != cand["code"] for f in r["laborFunctions"]
                     if f["code"] not in {x["code"] for x in cand["functions"]})
    res = build_skeleton(LLMClient(FakeBackend([draft_with(cand["code"], [other])])), req)
    c = res.value.competencies[0]
    assert c.labor_functions == [] and c.standard == "" and c.labor_functions_source == ""
    assert any(NO_FUNCTION_NOTE in n for n in res.notes)


def test_unknown_standard_is_dropped():
    req = request_with_candidates()
    res = build_skeleton(LLMClient(FakeBackend([draft_with("06.999", ["A/01.6"])])), req)
    c = res.value.competencies[0]
    assert c.standard == "" and c.labor_functions == []
    assert any("06.999" in n for n in res.notes)


def test_no_candidates_clears_model_codes_and_adds_note():
    req = dpp("Кулинарное искусство")
    res = build_skeleton(LLMClient(FakeBackend([draft_with("06.015", ["C/14.6"])])), req)
    c = res.value.competencies[0]
    assert c.standard == "" and c.labor_functions == [] and NOT_FOUND_NOTE in res.notes


def test_dop_clears_model_codes_without_extra_notes():
    req = Request(topic="Python для школьников", volume=16, template="dop")
    res = build_skeleton(LLMClient(FakeBackend([draft_with("06.015", ["C/14.6"])])), req)
    assert res.value.competencies[0].standard == "" and NOT_FOUND_NOTE not in res.notes


def test_attached_standard_codes_are_marked_as_from_file():
    ref = from_text("st.txt", DOCX_STYLE)
    req = request_with_candidates(references=[ref])
    res = build_skeleton(LLMClient(FakeBackend([draft_with("99.001", ["A/01.6"])])), req)
    c = res.value.competencies[0]
    assert c.standard == "99.001" and c.labor_functions == ["A/01.6"] and c.labor_functions_source == "reference"


# ---- нормативная база, документ, отчёт ------------------------------------------------------------------------

def chosen(references=None):
    req = request_with_candidates(references=references)
    cand = req.profstandard_candidates[0]
    res = build_skeleton(LLMClient(FakeBackend([draft_with(cand["code"], [cand["functions"][0]["code"]])])), req)
    return res.value, req


def test_normative_items_for_dpp_without_standard_has_placeholder_and_confirmed_acts():
    sk = Skeleton.from_dict(json.loads(draft()))
    items = normative_items("dpp_pk", sk, dpp("Кулинарное искусство"))
    titles = {i["title"][:40]: i["status"] for i in items}
    assert any("273-ФЗ" in i["title"] and i["status"] == "confirmed" for i in items)
    assert any("№ 266" in i["title"] and "№ 499" in i["title"] and i["status"] == "confirmed" for i in items)
    assert items[-1]["status"] == "unconfirmed" and "укажите сами" in items[-1]["title"]
    assert titles


def test_normative_items_with_registry_standard_are_confirmed():
    sk, req = chosen()
    items = normative_items("dpp_pk", sk, req)
    ps = [i for i in items if i["kind"] == "profstandard"]
    assert len(ps) == 1 and ps[0]["status"] == "confirmed" and "по справочнику" in ps[0]["note"] and ps[0]["competencies"] == ["ПК-1"]
    assert all(i["status"] == "confirmed" for i in items)


def test_docx_dpp_has_acts_standard_and_function_cell():
    sk, req = chosen()
    text = doc_text(build_docx(sk, req))
    assert "№ 266" in text and "№ 499" in text and "273-ФЗ" in text
    cand = req.profstandard_candidates[0]
    assert cand["code"] in text and sk.competencies[0].labor_functions[0] in text and "подтверждён по справочнику" in text


def test_docx_dpp_without_standard_says_user_must_specify():
    sk = Skeleton.from_dict(json.loads(draft()))
    text = doc_text(build_docx(sk, dpp("Кулинарное искусство")))
    assert "подходящая трудовая функция не найдена" in text and "Профессиональный стандарт: укажите сами" in text


def test_docx_dop_has_order_629_in_preamble_and_no_profstandard_columns():
    sk = Skeleton.from_dict(json.loads(draft()))
    req = Request(topic="Python для школьников", volume=16, template="dop")
    text = doc_text(build_docx(sk, req))
    assert "Программа разработана в соответствии с" in text and "№ 629" in text
    assert "Трудовая функция" not in text and "профстандарт" not in text.lower()


def run_for(sk, req):
    return {"skeleton": sk.to_dict(), "request": req.to_dict(), "assumptions": [], "errors": [], "notes": [], "references": []}


def test_report_lists_chosen_standard_and_asks_to_check_it():
    sk, req = chosen()
    report = build_report(run_for(sk, req), None)
    item = next(i for i in report["checklist"] if i["number"] == 4)
    assert any(i["kind"] == "profstandard" and i["status"] == "confirmed" for i in item["details"]["items"])
    assert any(c["kind"] == "profstandard" for c in report["toConfirm"])
    basis = next(s for s in next(i for i in report["checklist"] if i["number"] == 2)["details"]["sections"] if "Основания" in s["title"])
    assert basis["status"] == "filled"


def test_report_basis_section_stays_unconfirmed_without_standard():
    sk = Skeleton.from_dict(json.loads(draft()))
    report = build_report(run_for(sk, dpp("Кулинарное искусство")), None)
    basis = next(s for s in next(i for i in report["checklist"] if i["number"] == 2)["details"]["sections"] if "Основания" in s["title"])
    assert basis["status"] == "unconfirmed"
    assert any(c["kind"] == "sources" for c in report["toConfirm"])


def test_competency_map_and_csv_show_standard_and_function_titles():
    sk, req = chosen()
    cmap = build_competency_map(sk, None, None, req.profstandard_candidates)
    c = cmap["competencies"][0]
    assert c["standardTitle"] and c["laborFunctionDetails"][0]["title"] and c["laborFunctionsStatus"] == "confirmed"
    row = competency_map_csv_rows(cmap)[1]
    assert req.profstandard_candidates[0]["code"] in row[1] and "подтверждён" in row[1] and sk.competencies[0].labor_functions[0] in row[2]


def test_methodist_cannot_forge_standard_through_patch():
    sk, req = chosen()
    forged = Skeleton.from_dict(sk.to_dict())
    forged.competencies[0].labor_functions = ["A/01.6", "Z/99.9"]
    forged.competencies[0].standard = "99.999"
    apply_methodist_edits(sk, forged)
    c = forged.competencies[0]
    assert c.standard == sk.competencies[0].standard and c.labor_functions == sk.competencies[0].labor_functions


def test_verify_competencies_without_template_requirement_is_silent():
    sk = Skeleton.from_dict(json.loads(draft()))
    req = Request(topic="Python", volume=16, template="dop")
    assert verify_competencies(sk, req) == []


def test_project_api_returns_chosen_standards_for_screen(tmp_path):
    from test_projects_api import make
    from test_pipeline_steps import intake_reply

    func = next(r for r in all_profstandards() if r["code"] == "06.042")["laborFunctions"][0]["code"]
    answers = {"template": "повышение квалификации", "volume": "16", "entryLevel": "без опыта", "attestation": "зачёт", "form": "очно"}
    c, _ = make(tmp_path, intake_reply(topic="Большие данные и машинное обучение", audience="аналитики"), draft_with("06.042", [func]))
    pid = c.post("/projects", json={"text": "Программа повышения квалификации по большим данным"}).json()["id"]
    p = c.post(f"/projects/{pid}/answers", json={"params": {"audience": "аналитики", "volume": 16}, "answers": answers, "skip": False}).json()
    assert p["stage"] == "approve"
    view = p["profstandards"]
    assert [v["code"] for v in view] == ["06.042"] and view[0]["status"] == "confirmed" and view[0]["competencies"] == ["ПК-1"]
    assert view[0]["functions"][0]["code"] == func and view[0]["functions"][0]["title"]
    assert p["skeleton"]["competencies"][0]["laborFunctionsSource"] == "registry"


def test_template_confirms_act_only_with_source_and_check_date():
    from app.templates.registry import TemplateError, validate_template

    tpl = copy.deepcopy(load_templates()["dpp_pk"])
    tpl["normativeBase"][0].pop("checkedAt")
    with pytest.raises(TemplateError, match="без ссылки на источник"):
        validate_template(tpl, "t.json")
    tpl = copy.deepcopy(load_templates()["dpp_pk"])
    tpl["normativePlacement"] = "somewhere"
    with pytest.raises(TemplateError, match="normativePlacement"):
        validate_template(tpl, "t.json")


@pytest.mark.parametrize("topic,first,also", [
    ("Бизнес и системный анализ", "06.022", "06.015"),
    ("Анализ данных на Python", "06.042", "06.001"),
    ("Управление ИТ-проектами", "06.016", None),
    ("Базы данных и SQL", "06.011", None),
    ("Преподаватель колледжа", "01.015", None),
    ("ИИ в работе учителя", None, "01.001"),
    ("Информационная безопасность", "06.033", "06.032"),
])
def test_keyword_matching_handles_russian_word_forms(topic, first, also):
    codes = [c["code"] for c in select_candidates(dpp(topic), [], DAY)]
    assert not first or codes[0] == first
    assert not also or also in codes


def test_uncovered_outcome_is_attached_by_code_when_model_fails_three_times():
    d = json.loads(draft())
    for m in d["modules"]:
        for t in m["topics"]:
            t["outcomeIds"] = [o for o in t.get("outcomeIds", []) if o != d["outcomes"][0]["id"]]
    bad = json.dumps(d, ensure_ascii=False)
    res = build_skeleton(LLMClient(FakeBackend([bad, bad, bad])), dpp("Кулинарное искусство"))
    assert res.ok and res.attempts == 3
    assert any("не был раскрыт" in n and d["outcomes"][0]["id"] in n for n in res.notes)


def test_truncated_skeleton_reply_is_retried_once_with_shorter_hint():
    from app.llm.backends import RawResponse

    backend = FakeBackend([RawResponse("{", 10, 8000, finish_reason="length"), draft()])
    res = build_skeleton(LLMClient(backend), dpp("Кулинарное искусство"))
    assert res.ok and len(backend.calls) == 2
    assert "оборвался из-за длины" in backend.calls[1]["messages"][-1]["content"]


def test_many_invented_codes_give_one_note():
    req = request_with_candidates()
    cand = req.profstandard_candidates[0]
    real = cand["functions"][0]["code"]
    invented = [f"Z/{i:02d}.9" for i in range(10, 70)]
    res = build_skeleton(LLMClient(FakeBackend([draft_with(cand["code"], [real] + invented)])), req)
    removed = [n for n in res.notes if "удалено" in n and "справочнике" in n]
    assert len(removed) == 1 and "60" in removed[0]
    assert not any(n.startswith("Код Z/") for n in res.notes)


def test_rank_ignores_boilerplate_words_common_to_most_functions():
    from app.pipeline.profstandards import rank_functions
    boiler = "в рамках поддержки процессов создания и сопровождения"
    titles = {"A/01": f"Тестирование интерфейса {boiler}", "A/02": f"Планирование коммуникаций {boiler}",
              "A/03": f"Регистрация запросов {boiler}", "A/04": f"Согласование требований {boiler}"}
    # «создания и сопровождения» есть во всех функциях: совпадение по ним ничего не значит
    assert rank_functions(list(titles), titles, "Создание и сопровождение систем", [], list(titles)) == []
    assert rank_functions(list(titles), titles, "Тестирование систем", [], list(titles)) == ["A/01"]
