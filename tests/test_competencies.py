import copy
import json

from app.llm import LLMClient
from app.models import Competency, Outcome, Request, Skeleton
from app.pipeline.competencies import normalize_competencies
from app.pipeline.skeleton import build_skeleton
from app.validators import check_skeleton
from app.validators.competency_map import build_competency_map, competency_map_csv_rows
from fakes import FakeBackend

from test_assessment import M1, M2, OK, reply, skeleton
from test_lectures_api import approved_project, make
from test_pipeline_steps import draft, intake_reply
from test_validators import base


def sk_two_modules():
    sk, _ = skeleton()
    return sk


def codes(sk):
    return {i.code for i in check_skeleton(sk, 16).issues}


def test_old_skeleton_without_competencies_reads_and_round_trips():
    d = base()
    sk = Skeleton.from_dict(d)
    assert sk.competencies == []
    sk.competencies = [Competency(id="ПК-1", title="Работа", outcome_ids=["З1", "У1"], labor_function_note="ТФ")]
    again = Skeleton.from_dict(sk.to_dict())
    assert again.competencies[0].outcome_ids == ["З1", "У1"] and again.competencies[0].labor_function_note == "ТФ"


def test_model_gives_no_competencies_grouped_by_module():
    sk = sk_two_modules()
    sk.competencies = []
    notes = normalize_competencies(sk)
    assert notes and "по модулям" in notes[0]
    assert [c.id for c in sk.competencies] == ["ПК-1", "ПК-2"]
    assert sk.competencies[0].title == "Основы" and sk.competencies[0].provenance == "code"
    assert {o for c in sk.competencies for o in c.outcome_ids} == {"З1", "У1"}


def test_unknown_id_removed_and_duplicate_kept_in_first():
    sk = sk_two_modules()
    sk.competencies = [Competency("a", "Раз", ["З1", "Нет9"]), Competency("b", "Два", ["З1", "У1"])]
    normalize_competencies(sk)
    assert [c.outcome_ids for c in sk.competencies] == [["З1"], ["У1"]]


def test_unassigned_outcome_goes_to_competency_of_its_module_and_numbering():
    sk = sk_two_modules()
    sk.competencies = [Competency("x", "Раз", ["З1"]), Competency("y", "", [])]
    notes = normalize_competencies(sk)
    assert notes
    assert [c.id for c in sk.competencies] == ["ПК-1", "ПК-2"]
    assert sk.competencies[1].outcome_ids == ["У1"] and sk.competencies[1].title == "Практика"
    assert all(c.id.startswith("ПК-") and ord(c.id[0]) > 127 for c in sk.competencies)


def test_general_program_numbers_competencies_without_code():
    sk = sk_two_modules()
    sk.competencies = []
    normalize_competencies(sk, "dop")
    assert [c.id for c in sk.competencies] == ["1", "2"]


def test_empty_title_replaced():
    sk = sk_two_modules()
    sk.competencies = [Competency("x", "  ", ["З1", "У1"])]
    normalize_competencies(sk)
    assert "уточните" in sk.competencies[0].title


def test_checks_find_each_problem():
    sk = sk_two_modules()
    sk.competencies = []
    assert codes(sk) >= {"competency.none"}
    sk.competencies = [Competency("ПК-1", "", ["З1"]), Competency("ПК-2", "Т", ["З1"]), Competency("ПК-3", "Пусто", [])]
    got = codes(sk)
    assert {"competency.title-empty", "competency.duplicate", "competency.empty", "competency.unassigned", "competency.kinds"} <= got
    sk.competencies = [Competency("ПК-1", "Т", ["З1", "У1"])]
    assert not [c for c in codes(sk) if c.startswith("competency")]


def test_skeleton_step_keeps_competencies_without_extra_call():
    c = LLMClient(FakeBackend([draft()]))
    res = build_skeleton(c, Request(topic="Python", volume=16, template="dop"))
    assert res.ok and res.attempts == 1 and res.value.competencies[0].id == "1"
    assert res.value.competencies[0].provenance == "model"
    assert not res.notes


def test_skeleton_step_notes_when_grouped_by_code():
    d = json.loads(draft())
    d.pop("competencies")
    res = build_skeleton(LLMClient(FakeBackend([json.dumps(d, ensure_ascii=False)])), Request(topic="Python", volume=16))
    assert res.ok and any("по модулям" in n for n in res.notes)
    assert all(c.provenance == "code" for c in res.value.competencies)


def test_skeleton_step_drops_competency_ids_from_topics():
    d = json.loads(draft())
    d["modules"][0]["topics"][0]["outcomeIds"] = ["З1", "ПК-4"]
    res = build_skeleton(LLMClient(FakeBackend([json.dumps(d, ensure_ascii=False)])), Request(topic="Python", volume=16))
    assert res.ok and res.attempts == 1
    assert "ПК-4" not in res.value.modules[0].topics[0].outcome_ids
    assert any("ПК-4" in n for n in res.notes)


def kit_for(sk, req):
    from app.pipeline.assessment import build_assessment
    return build_assessment(LLMClient(FakeBackend([reply(M1), OK, reply(M2), OK])), sk, req)


def test_map_counts_means_and_statuses():
    sk, req = skeleton()
    todo = build_competency_map(sk)
    assert all(o["status"] == "todo" for c in todo["competencies"] for o in c["outcomes"])
    kit = kit_for(sk, req)
    m = build_competency_map(sk, kit)
    o = m["competencies"][0]["outcomes"][0]
    assert o["id"] == "З1" and o["means"] == 3 and o["status"] == "ok" and o["topics"][0]["moduleId"] == "m1"
    assert len(o["questions"]) == 2 and len(o["tasks"]) == 1
    assert m["summary"] == {"competencies": 1, "outcomes": 2, "outcomesWithTopic": 2, "outcomesWithEnoughMeans": 2}
    sk.modules[1].topics[0].outcome_ids = []
    bad = build_competency_map(sk, kit)
    ym = [o for c in bad["competencies"] for o in c["outcomes"] if o["id"] == "У1"][0]
    assert ym["status"] == "error" and bad["competencies"][0]["status"] == "error"


def test_map_csv_header():
    sk, req = skeleton()
    rows = competency_map_csv_rows(build_competency_map(sk, kit_for(sk, req)))
    assert rows[0] == ["Компетенция", "Профстандарт", "Трудовые функции", "Результат", "Вид", "Темы", "Темы с лекциями", "Вопросы", "Задания",
                       "Итоговый тест", "Критерии аттестации", "Средств", "Статус"]
    assert len(rows) == 3


def test_api_map_json_and_patch_provenance(tmp_path):
    c, backend = make(tmp_path, intake_reply(audience="школьники"), draft())
    pid, p = approved_project(c, backend)
    r = c.get(f"/projects/{pid}/competency-map")
    assert r.status_code == 200 and r.json()["summary"]["competencies"] == 1
    assert c.get(f"/projects/{pid}/export/json").json()["competencyMap"]["summary"]["outcomes"] == 2
    rep = c.get(f"/projects/{pid}/report").json()
    item = [i for i in rep["checklist"] if i["number"] == 3][0]
    assert item["message"].startswith("Компетенций: 1, результатов: 2.") and "competencyMap" in item["details"]


def test_patch_marks_changed_competency_only(tmp_path):
    from test_projects_api import make as make2, to_approve
    c, _ = make2(tmp_path, intake_reply(audience="школьники"), draft())
    pid, p = to_approve(c)
    sk = copy.deepcopy(p["skeleton"])
    assert sk["competencies"][0]["provenance"] == "model"
    sk["competencies"][0]["provenance"] = "methodist"
    same = c.patch(f"/projects/{pid}/skeleton", json=sk).json()["project"]["skeleton"]["competencies"][0]
    assert same["provenance"] == "model"
    sk["competencies"][0]["title"] = "Моя компетенция"
    comp = c.patch(f"/projects/{pid}/skeleton", json=sk).json()["project"]["skeleton"]["competencies"][0]
    assert comp["provenance"] == "methodist"


def docx_tables(sk, req, kit=None):
    from io import BytesIO
    from docx import Document
    from app.export.docx import build_docx
    doc = Document(BytesIO(build_docx(sk, req, kit)))
    return [[c.text for c in t.rows[0].cells] for t in doc.tables]


def test_docx_competency_table_per_template_and_map():
    sk, req = skeleton()
    kit = kit_for(sk, req)
    req.template = "dpp_pk"
    heads = docx_tables(sk, req, kit)
    assert ["Компетенция", "Трудовая функция (код)", "Знания", "Умения", "Навыки"] in heads
    assert ["Компетенция / результат", "Темы", "Вопросы", "Задания", "Итог"] in heads
    req.template = "dop"
    heads = docx_tables(sk, req, kit)
    assert ["Компетенция", "Знания", "Умения", "Навыки"] in heads
    assert not any("Трудовая функция (код)" in h for h in heads)
