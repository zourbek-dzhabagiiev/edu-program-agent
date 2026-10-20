import json
from xml.etree import ElementTree as ET

from app.llm import LLMClient
from fakes import FakeBackend
from app.models import Request
from app.pipeline.assessment import build_assessment
from app.pipeline.skeleton import build_skeleton
from app.validators.assessment import check_module_assessment

from test_pipeline_steps import draft


def q(oid, text, answer=1, opts=None):
    return {"text": text, "options": opts or [f"{text} а", f"{text} б", f"{text} в", f"{text} г"],
            "answer": answer, "outcomeId": oid, "difficulty": "medium"}


def task(oids):
    return {"title": "Задание", "description": "Сделайте и сдайте.", "topicIds": ["t1"], "outcomeIds": oids,
            "criteria": [{"text": "а", "weight": 3}, {"text": "б", "weight": 1}, {"text": "в", "weight": 1}]}


def skeleton():
    req = Request(topic="Python", volume=16)
    return build_skeleton(LLMClient(FakeBackend([draft()])), req).value, req


def reply(data):
    return json.dumps(data, ensure_ascii=False)


OK = json.dumps({"answers": [], "problems": []})
M1 = {"questions": [q("Зн1", "в1"), q("Зн1", "в2")], "tasks": [task(["Зн1"])]}
M2 = {"questions": [q("Ум1", "в3"), q("Ум1", "в4")], "tasks": [task(["Ум1"])]}


def test_builds_keys_ids_and_percent_points():
    sk, req = skeleton()
    kit = build_assessment(LLMClient(FakeBackend([reply(M1), OK, reply(M2), OK])), sk, req)
    assert kit["ok"] and kit["coverage"] == {"Зн1": 3, "Ум1": 3}
    m1 = kit["modules"][0]
    assert [x["id"] for x in m1["questions"]] == ["m1-q1", "m1-q2"]
    for x in m1["questions"]:
        assert x["options"][x["answer"]].endswith("б")
    assert [c["points"] for c in m1["tasks"][0]["criteria"]] == [60, 20, 20]


def test_weak_coverage_is_fed_back():
    sk, req = skeleton()
    bad = {"questions": [q("Зн1", "в1")], "tasks": []}
    backend = FakeBackend([reply(bad), reply(M1), OK, reply(M2), OK])
    kit = build_assessment(LLMClient(backend), sk, req)
    assert kit["ok"] and kit["modules"][0]["attempts"] == 2
    assert "Зн1 проверяется 1" in backend.calls[1]["messages"][1]["content"]


def test_unfixable_module_is_reported_not_hidden():
    sk, req = skeleton()
    bad = reply({"questions": [], "tasks": []})
    kit = build_assessment(LLMClient(FakeBackend([bad, bad, bad, reply(M2), OK])), sk, req)
    assert not kit["ok"] and kit["uncovered"] == ["Зн1"] and kit["modules"][0]["errors"]


def test_validator_catches_bad_questions():
    data = {"questions": [q("Зн1", "x", answer=7, opts=["a", "a", "b", "c"]), q("Чужой", "y")], "tasks": []}
    errs = check_module_assessment(data, ["Зн1"], needs_task=True)
    text = "\n".join(errs)
    assert "4 непустых разных" in text and "answer" in text and "Чужой" in text and "хотя бы одно задание" in text


def test_junk_options_and_single_difficulty_are_rejected():
    four = [q("Зн1", f"в{i}", opts=["a1", "b1", "c1", "answer"]) for i in range(4)]
    errs = "\n".join(check_module_assessment({"questions": four, "tasks": [task(["Зн1"])]}, ["Зн1"], True))
    assert "служебное или шаблонное" in errs and "одной сложности" in errs


def test_too_many_tasks_for_practice_hours():
    data = {"questions": [q("Зн1", "в1"), q("Зн1", "в2")], "tasks": [task(["Зн1"]), task(["Зн1"])]}
    assert any("Заданий не больше 1" in e for e in check_module_assessment(data, ["Зн1"], True, max_tasks=1))


def _mismatch(first_reply, label="q1"):
    """Ответ рецензента, расходящийся с ключом первого вопроса при любом перемешивании."""
    kit0 = build_assessment(LLMClient(FakeBackend([first_reply, OK, reply(M2), OK])), *skeleton())
    key = "ABCD"[kit0["modules"][0]["questions"][int(label[1:]) - 1]["answer"]]
    other = "ABCD"[("ABCD".index(key) + 1) % 4]
    return json.dumps({"answers": [{"id": label, "solution": "считаю иначе", "letter": other}], "problems": []})


def test_key_mismatch_triggers_one_repair_and_is_kept_if_not_fixed():
    sk, req = skeleton()
    flagged = _mismatch(reply(M1))
    backend = FakeBackend([reply(M1), flagged, reply(M1), flagged, reply(M2), OK])
    kit = build_assessment(LLMClient(backend), sk, req)
    m1 = kit["modules"][0]
    assert m1["repaired"] and m1["flagged"] == 1 and "считаю иначе" in m1["quarantined"][0]["review"]
    assert len(m1["questions"]) == 1 and kit["summary"]["quarantined"] == 1
    assert "q1: " in backend.calls[2]["messages"][1]["content"]
    assert kit["flagged"] == 1 and kit["ok"]


def test_task_remark_is_kept_for_methodist_without_costly_repair():
    sk, req = skeleton()
    remark = json.dumps({"answers": [], "problems": [{"id": "z1", "problem": "не задано равенство"}]})
    backend = FakeBackend([reply(M1), remark, reply(M2), OK])
    kit = build_assessment(LLMClient(backend), sk, req)
    assert len(backend.calls) == 4 and not kit["modules"][0]["repaired"]
    assert kit["modules"][0]["tasks"][0]["review"] == "не задано равенство" and kit["flagged"] == 1


def test_unknown_review_labels_are_ignored():
    sk, req = skeleton()
    stray = json.dumps({"answers": [{"id": "q99", "solution": "x", "letter": "A"}],
                        "problems": [{"id": "Z7", "problem": "нет такого"}]})
    backend = FakeBackend([reply(M1), stray, reply(M2), OK])
    kit = build_assessment(LLMClient(backend), sk, req)
    assert len(backend.calls) == 4 and kit["flagged"] == 0


def test_repair_that_fixes_flags_replaces_result():
    sk, req = skeleton()
    kit = build_assessment(LLMClient(FakeBackend([reply(M1), _mismatch(reply(M1)), reply(M1), OK, reply(M2), OK])), sk, req)
    assert kit["modules"][0]["repaired"] and kit["flagged"] == 0


def test_reviewer_answer_is_compared_with_key_by_code():
    sk, req = skeleton()
    first = reply(M1)
    kit0 = build_assessment(LLMClient(FakeBackend([first, OK, reply(M2), OK])), sk, req)
    key = "ABCD"[kit0["modules"][0]["questions"][0]["answer"]]
    other = "ABCD"[("ABCD".index(key) + 1) % 4]
    wrong = json.dumps({"answers": [{"id": "q1", "solution": "считаю иначе", "letter": other}], "problems": []})
    kit = build_assessment(LLMClient(FakeBackend([first, wrong, first, wrong, reply(M2), OK])), sk, req)
    q1 = kit["modules"][0]["quarantined"][0]
    assert f"ответ {other}, ключ {key}" in q1["review"] and "считаю иначе" in q1["review"]
    none = json.dumps({"answers": [{"id": "q2", "solution": "нет верного", "letter": "none"}], "problems": []})
    kit = build_assessment(LLMClient(FakeBackend([first, none, first, none, reply(M2), OK])), sk, req)
    assert "не нашёл верного" in kit["modules"][0]["quarantined"][0]["review"]


def test_failed_review_does_not_break_the_step_and_is_reported():
    from app.llm.errors import TruncatedResponse

    class Boom(FakeBackend):
        def __call__(self, model, messages, max_tokens, temperature, json_mode):
            if messages[0]["content"].startswith("Ты рецензент"):
                raise TruncatedResponse("обрезан")
            return super().__call__(model, messages, max_tokens, temperature, json_mode)

    sk, req = skeleton()
    kit = build_assessment(LLMClient(Boom([reply(M1), reply(M2)])), sk, req)
    assert kit["ok"] and [m["reviewed"] for m in kit["modules"]] == [False, False]


def test_missing_coverage_is_topped_up_with_only_missing_questions():
    sk, req = skeleton()
    short = {"questions": [q("Зн1", "в1"), q("Зн1", "в2")], "tasks": [task(["Зн1"])]}
    thin = {"questions": [], "tasks": [task(["Ум1"])]}
    extra = {"questions": [q("Ум1", "в4")], "tasks": []}
    backend = FakeBackend([reply(short), OK, reply(thin), reply(extra), OK])
    kit = build_assessment(LLMClient(backend), sk, req)
    m2 = kit["modules"][1]
    assert kit["ok"] and not m2["errors"] and len(m2["questions"]) == 1
    assert "ещё 1 вопрос" in backend.calls[3]["messages"][1]["content"]


def test_extra_tasks_are_trimmed_by_code_not_rejected():
    sk, req = skeleton()
    many = {"questions": [q("Ум1", "в3"), q("Ум1", "в4")], "tasks": [task(["Ум1"]), task(["Ум1"]), task(["Ум1"])]}
    kit = build_assessment(LLMClient(FakeBackend([reply(M1), OK, reply(many), OK])), sk, req)
    assert not kit["modules"][1]["errors"] and len(kit["modules"][1]["tasks"]) <= 3


def test_one_line_code_is_rejected():
    bad = q("Зн1", "x = 7; if x > 5: print('a') else: print('b')")
    assert any("в одну строку" in e for e in check_module_assessment({"questions": [bad, q("Зн1", "в2")], "tasks": [task(["Зн1"])]}, ["Зн1"], True))


def test_malformed_topup_question_does_not_wipe_module():
    sk, req = skeleton()
    short = {"questions": [q("Зн1", "в1"), q("Зн1", "в2")], "tasks": [task(["Зн1"])]}
    thin = {"questions": [], "tasks": [task(["Ум1"])]}
    junk = {"questions": [{"text": "без полей"}], "tasks": []}
    kit = build_assessment(LLMClient(FakeBackend([reply(short), OK, reply(thin), reply(junk), reply(junk)])), sk, req)
    m2 = kit["modules"][1]
    assert len(m2["tasks"]) == 1 and m2["errors"]


def test_multiline_code_is_not_flagged_as_one_line():
    ok = q("Зн1", 'Что выведет код?\n\nx = 10\nif x > 5:\n    print("a")\nelse:\n    print("b")')
    errs = check_module_assessment({"questions": [ok, q("Зн1", "в2")], "tasks": [task(["Зн1"])]}, ["Зн1"], True)
    assert not any("в одну строку" in e for e in errs)


def test_numbered_options_are_rejected():
    bad = q("Зн1", "в1", opts=["1. а", "2. б", "3. в", "4. г"])
    assert any("нумеруются" in e for e in check_module_assessment({"questions": [bad, q("Зн1", "в2")], "tasks": [task(["Зн1"])]}, ["Зн1"], True))


def test_task_without_outcomes_does_not_wipe_module():
    sk, req = skeleton()
    broken = dict(task(["Зн1"]))
    del broken["outcomeIds"]
    bad = {"questions": [q("Зн1", "в1"), q("Зн1", "в2")], "tasks": [task(["Зн1"]), broken]}
    kit = build_assessment(LLMClient(FakeBackend([reply(bad)] * 3 + [OK, reply(M2), OK])), sk, req)
    m1 = kit["modules"][0]
    assert len(m1["questions"]) == 2 and len(m1["tasks"]) == 1 and m1["errors"]


def test_coverage_gap_costs_one_small_call_not_full_rewrites():
    sk, req = skeleton()
    short = {"questions": [q("Зн1", "в1"), q("Зн1", "в2")], "tasks": [task(["Зн1"])]}
    thin = {"questions": [], "tasks": [task(["Ум1"])]}
    extra = {"questions": [q("Ум1", "в4")], "tasks": []}
    backend = FakeBackend([reply(short), OK, reply(thin), reply(extra), OK])
    build_assessment(LLMClient(backend), sk, req)
    assert len(backend.calls) == 5


def test_failed_review_is_retried_once():
    from app.llm.errors import TruncatedResponse

    class Flaky(FakeBackend):
        failed = False

        def __call__(self, model, messages, max_tokens, temperature, json_mode):
            if messages[0]["content"].startswith("Ты рецензент") and not self.failed:
                self.failed = True
                raise TruncatedResponse("обрезан")
            return super().__call__(model, messages, max_tokens, temperature, json_mode)

    sk, req = skeleton()
    kit = build_assessment(LLMClient(Flaky([reply(M1), OK, reply(M2), OK])), sk, req)
    assert all(m["reviewed"] for m in kit["modules"])


def test_llm_failure_in_one_module_keeps_the_others():
    from app.llm.errors import TruncatedResponse

    class Boom(FakeBackend):
        def __call__(self, model, messages, max_tokens, temperature, json_mode):
            if "Модуль 2" in messages[-1]["content"] and not messages[0]["content"].startswith("Ты рецензент"):
                raise TruncatedResponse("обрезан")
            return super().__call__(model, messages, max_tokens, temperature, json_mode)

    sk, req = skeleton()
    kit = build_assessment(LLMClient(Boom([reply(M1), OK])), sk, req)
    assert kit["modules"][0]["questions"] and "сервис генерации не ответил" in kit["modules"][1]["errors"][0]
    assert not kit["ok"] and kit["summary"]["modulesWithErrors"] == ["m2"]


def test_budget_exhaustion_returns_partial_result():
    from app.llm.errors import BudgetExceeded

    class Broke(FakeBackend):
        def __call__(self, model, messages, max_tokens, temperature, json_mode):
            if "Модуль 2" in messages[-1]["content"]:
                raise BudgetExceeded("лимит")
            return super().__call__(model, messages, max_tokens, temperature, json_mode)

    sk, req = skeleton()
    kit = build_assessment(LLMClient(Broke([reply(M1), OK])), sk, req)
    assert kit["budgetExceeded"] and kit["modules"][0]["questions"] and "бюджет" in kit["modules"][1]["errors"][0]


def test_unknown_outcome_in_topic_does_not_crash():
    sk, req = skeleton()
    sk.modules[0].topics[0].outcome_ids.append("Нет1")
    kit = build_assessment(LLMClient(FakeBackend([reply(M1), OK, reply(M2), OK])), sk, req)
    assert kit["modules"][0]["questions"]


def test_control_characters_from_model_are_removed():
    from app.export.docx import build_docx
    from app.export.lms import to_moodle_xml

    sk, req = skeleton()
    dirty = {"questions": [q("Зн1", "в\x00опрос\x0b1"), q("Зн1", "в2")], "tasks": [task(["Зн1"])]}
    kit = build_assessment(LLMClient(FakeBackend([reply(dirty), OK, reply(M2), OK])), sk, req)
    ET.fromstring(to_moodle_xml(kit, {"m1": "Модуль 1"}))
    build_docx(sk, req, kit)
    assert "\x00" not in kit["modules"][0]["questions"][0]["text"]


def test_summary_lists_unreviewed_modules():
    from app.llm.errors import TruncatedResponse

    class NoReview(FakeBackend):
        def __call__(self, model, messages, max_tokens, temperature, json_mode):
            if messages[0]["content"].startswith("Ты рецензент"):
                raise TruncatedResponse("обрезан")
            return super().__call__(model, messages, max_tokens, temperature, json_mode)

    sk, req = skeleton()
    kit = build_assessment(LLMClient(NoReview([reply(M1), reply(M2)])), sk, req)
    assert kit["summary"]["unreviewedModules"] == ["m1", "m2"] and kit["summary"]["questions"] == 4


def test_doubtful_key_stays_in_kit_when_quarantine_would_break_coverage():
    sk, req = skeleton()
    minimal = reply({"questions": [q("Зн1", "в1")], "tasks": [task(["Зн1"])]})
    flagged = _mismatch(minimal)
    kit = build_assessment(LLMClient(FakeBackend([minimal, flagged, minimal, flagged, reply(M2), OK])), sk, req)
    m1 = kit["modules"][0]
    assert not m1["quarantined"] and m1["questions"][0]["review"] and kit["summary"]["keyDoubts"] == 1
    assert kit["uncovered"] == []


def test_partial_top_up_progress_is_accepted():
    sk, req = skeleton()
    short = {"questions": [q("Зн1", "в1"), q("Зн1", "в2")], "tasks": [task(["Зн1"])]}
    thin = {"questions": [], "tasks": []}
    one = {"questions": [q("Ум1", "в3")], "tasks": [task(["Ум1"])]}
    two = {"questions": [q("Ум1", "в5")], "tasks": []}
    backend = FakeBackend([reply(short), OK, reply(one), reply(two), OK])
    kit = build_assessment(LLMClient(backend), sk, req)
    assert kit["modules"][1]["errors"] == [] and kit["ok"]


def test_quarantine_uses_coverage_of_the_whole_kit():
    sk, req = skeleton()
    ok_m1 = {"questions": [q("Зн1", "в1"), q("Зн1", "в2")], "tasks": [task(["Зн1"])]}
    m2 = {"questions": [q("Ум1", "в3"), q("Ум1", "в4")], "tasks": [task(["Ум1"])]}
    kit0 = build_assessment(LLMClient(FakeBackend([reply(ok_m1), OK, reply(m2), OK])), sk, req)
    key = "ABCD"[kit0["modules"][1]["questions"][0]["answer"]]
    other = "ABCD"[("ABCD".index(key) + 1) % 4]
    wrong = json.dumps({"answers": [{"id": "q1", "solution": "иначе", "letter": other}], "problems": []})
    # во втором модуле у Ум1 ровно 3 средства, локально вывести вопрос можно (остаётся 2): проверяем глобальный путь через Зн1
    wrong_m1 = _mismatch(reply(ok_m1))
    kit = build_assessment(LLMClient(FakeBackend([reply(ok_m1), wrong_m1, reply(ok_m1), wrong_m1, reply(m2), wrong, reply(m2), wrong])), sk, req)
    assert kit["summary"]["quarantined"] >= 1


def test_near_duplicate_questions_and_same_meaning_options_are_rejected():
    dup1 = q("Зн1", "Какое значение будет у переменной result после выполнения кода x = 5 y = 10 result = x + y print(result)")
    dup2 = q("Зн1", "Какое значение будет у переменной result после выполнения кода x = 10 y = 5 result = x + y print(result)")
    errs = "\n".join(check_module_assessment({"questions": [dup1, dup2], "tasks": [task(["Зн1"])]}, ["Зн1"], True))
    assert "почти повторяет" in errs
    same = q("Зн1", "в1", opts=["''", "'' (пустая строка)", "None", "0"])
    assert any("совпадают по смыслу" in e for e in check_module_assessment({"questions": [same, q("Зн1", "в2")], "tasks": [task(["Зн1"])]}, ["Зн1"], True))
    distinct = [q("Зн1", "Что делает цикл for в Python при обходе списка из пяти элементов"), q("Зн1", "Как называется ошибка при делении числа на ноль в Python программе")]
    assert not any("повторяет" in e for e in check_module_assessment({"questions": distinct, "tasks": [task(["Зн1"])]}, ["Зн1"], True))


def test_module_is_retried_once_after_truncation_or_429(monkeypatch):
    from app.llm.errors import GatewayError, TruncatedResponse
    from app.pipeline import assessment as mod

    monkeypatch.setattr(mod, "RETRY_PAUSE_S", 0)

    def run(error):
        fired = []

        class Once(FakeBackend):
            def __call__(self, model, messages, max_tokens, temperature, json_mode):
                if "Модуль 2" in messages[-1]["content"] and not messages[0]["content"].startswith("Ты рецензент") and not fired:
                    fired.append(1)
                    raise error
                return super().__call__(model, messages, max_tokens, temperature, json_mode)

        sk, req = skeleton()
        backend = Once([reply(M1), OK, reply(M2), OK])
        return build_assessment(LLMClient(backend), sk, req), backend

    kit, backend = run(TruncatedResponse("обрезан"))
    assert kit["ok"] and kit["modules"][1]["questions"]
    assert any("Отвечай короче" in c["messages"][-1]["content"] for c in backend.calls)
    kit, _ = run(GatewayError("Шлюз недоступен после 4 попыток (HTTP 429)"))
    assert kit["ok"] and kit["modules"][1]["questions"]
    kit, _ = run(GatewayError("Шлюз недоступен: HTTP 502"))
    assert not kit["ok"] and "сервис генерации не ответил" in kit["modules"][1]["errors"][0]


def test_code_like_options_differing_by_signs_are_not_duplicates():
    from app.validators.assessment import _same_meaning
    assert not _same_meaning("1", "-1")
    assert not _same_meaning("1-2-3", "1 2 3")
    assert not _same_meaning("Python3.11", "Python3 11")
    assert _same_meaning("Список.", "список")
    assert not _same_meaning("Aa", "aa")
    assert not _same_meaning("True", "true")
    assert not _same_meaning("'Hello'", "'hello'")
    assert _same_meaning("Hello world.", "Hello  world")
    assert _same_meaning("[1, 2]", "[1,2]")
