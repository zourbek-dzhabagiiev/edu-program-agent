from app.validators.originality import check_originality, collect_items, fingerprint, shingles
from app.validators.report import build_report

from test_report import run_data

REF = ("Студент должен уметь самостоятельно проектировать реляционную базу данных, нормализовать таблицы до третьей нормальной формы "
       "и обосновывать выбор типов данных для каждого столбца с учётом будущей нагрузки на систему хранения.")


def one(items, refs):
    return check_originality(items, refs)


def test_shingles_normalize_case_yo_and_punctuation():
    assert shingles("Всё, ЧТО нужно: раз два три", 3) == shingles("все что нужно раз два три", 3)


def test_copied_paragraph_is_error_with_fragment():
    res = one([("Цель", REF)], [REF])
    item = res["items"][0]
    assert item["status"] == "error" and item["share"] >= 0.9
    assert item["fragments"] and len(item["fragments"][0].split()) >= 12
    assert res["status"] == "error" and res["errors"] == 1


def test_paraphrase_is_ok():
    text = ("Слушатель сможет спроектировать структуру хранения данных, привести таблицы к нужному виду "
            "и объяснить, почему для столбцов выбраны именно такие типы.")
    res = one([("Цель", text)], [REF])
    assert res["items"][0]["status"] == "ok" and res["status"] == "ok"


def test_whitelisted_phrases_do_not_count():
    phrase = "Федеральный закон 273-ФЗ об образовании в Российской Федерации и итоговая аттестация"
    res = one([("Цель", phrase)], ["В документе упомянут " + phrase + " как основание."])
    assert res["items"][0]["status"] == "ok"


def test_no_references_is_ok_with_explanation():
    res = one([("Цель", REF)], [])
    assert res["status"] == "ok" and res["checked"] is False
    assert "сравнивать не с чем" in res["message"]


def test_partial_copy_warns():
    own = " ".join(f"слово{i}" for i in range(20))
    mixed = own + " " + " ".join(REF.split()[:12])
    res = one([("Тема", mixed)], [REF])
    assert res["items"][0]["status"] in ("warn", "error")


def test_short_item_is_not_judged():
    assert one([("Тема", "Введение в SQL")], ["Введение в SQL"])["items"][0]["status"] == "ok"


def test_thresholds_from_environment(monkeypatch):
    monkeypatch.setenv("COPY_ERROR", "0.99")
    monkeypatch.setenv("COPY_WARN", "0.98")
    half = REF + " " + " ".join(f"иное{i}" for i in range(len(REF.split())))
    assert one([("Цель", half)], [REF])["items"][0]["status"] == "ok"


def test_collect_items_covers_skeleton_kit_and_lectures():
    run, sk, _ = run_data()
    kit = {"modules": [{"moduleId": "M1", "questions": [{"id": "M1-q1", "text": "Вопрос", "options": ["а", "б"]}],
                        "tasks": [{"id": "M1-z1", "title": "Задание", "description": "Описание", "materials": "Данные",
                                   "criteria": [{"text": "Критерий"}]}]}],
           "finalTest": {"questionIds": []}, "attestation": {"criteria": [{"text": "Критерий аттестации"}]}}
    lectures = [{"moduleId": "M1", "lectures": [{"topicId": "M1-t1", "title": "Тема", "plan": [{"stage": "Начало", "content": "Текст"}],
                                                 "slides": [{"title": "Слайд", "bullets": ["пункт"], "code": "x = 1", "notes": "заметка"}],
                                                 "checkQuestions": ["Что такое x?"]}]}]
    ids = [i for i, _ in collect_items(sk, kit, lectures)]
    assert "Цель программы" in ids
    assert any(i.startswith("Результат") for i in ids) and any(i.startswith("Тема") for i in ids)
    assert any("M1-q1" in i for i in ids) and any("M1-z1" in i for i in ids)
    assert any("аттестации" in i for i in ids) and any("Слайд" in i for i in ids)


def test_report_has_originality_item_when_references_present():
    run, sk, _ = run_data()
    run["references"] = [{"name": "ref.txt", "kind": "txt", "chars": len(REF)}]
    report = build_report(run, None, None, [REF])
    items = {i["number"]: i for i in report["checklist"]}
    assert items[9]["title"].startswith("Нет дословного копирования") and items[9]["status"] in ("ok", "warn", "error")


def test_report_without_references_has_no_originality_item():
    run, _, _ = run_data()
    assert 9 not in {i["number"] for i in build_report(run, None)["checklist"]}


def test_fingerprint_gives_same_result_as_text():
    own = " ".join(f"слово{i}" for i in range(20))
    items = [("Цель", REF), ("Тема", own + " " + " ".join(REF.split()[:14])), ("Задание", own)]
    by_text, by_print = check_originality(items, [REF]), check_originality(items, [fingerprint(REF)])
    assert [(r["status"], r["share"], r["fragments"]) for r in by_text["items"]] == \
           [(r["status"], r["share"], r["fragments"]) for r in by_print["items"]]
    assert by_text["fragments"] == by_print["fragments"] and by_text["status"] == by_print["status"]
    fp = fingerprint(REF)
    assert fp == sorted(set(fp)) and all(len(h) == 16 for h in fp) and not any(w in " ".join(fp) for w in REF.split()[:5])
