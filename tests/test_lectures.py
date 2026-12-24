import json
from io import BytesIO

from pptx import Presentation

from app.export.pptx import build_pptx
from app.llm import LLMClient
from fakes import FakeBackend
from app.pipeline.lectures import build_lectures, lecture_topics, slides_for
from app.pipeline.skeleton import apportion
from app.validators.lectures import check_lectures

from test_assessment import skeleton


def plan(shares=(10, 50, 30, 10)):
    return [{"stage": f"Этап {i}", "share": s, "content": f"Содержание {i}"} for i, s in enumerate(shares, 1)]


def slide(kind="content", oids=("З1",), **kw):
    base = {"kind": kind, "title": "Заголовок", "bullets": ["Пункт"], "code": "", "notes": "Заметка", "outcomeIds": list(oids)}
    base.update(kw)
    return base


def lecture_for(spec, **over):
    n = spec["slides"]
    slides = [slide("title" if i == 0 else "summary" if i == n - 1 else "content", spec["outcomeIds"]) for i in range(n)]
    data = {"topicId": spec["topicId"], "plan": plan(), "slides": slides, "checkQuestions": ["Вопрос 1", "Вопрос 2"]}
    data.update(over)
    return data


def good_reply(specs):
    return json.dumps({"lectures": [lecture_for(s) for s in specs]}, ensure_ascii=False)


def test_minutes_split_by_shares_keeps_total():
    assert apportion(90, [10, 50, 30, 10]) == [9, 45, 27, 9]
    assert sum(apportion(45, [33, 33, 34])) == 45
    assert sum(apportion(135, [7, 13, 41, 39])) == 135


def test_slide_count_formula():
    assert [slides_for(h) for h in (1, 2, 4, 10)] == [4, 8, 12, 12]
    assert slides_for(0.5) == 4


def test_lecture_topics_use_lecture_hours_only():
    sk, _ = skeleton()
    specs = lecture_topics(sk, "m1")
    topics = {t.id: t for t in sk.modules[0].topics}
    assert [s["topicId"] for s in specs] == [t.id for t in sk.modules[0].topics if t.hours.lec > 0]
    for s in specs:
        assert s["minutes"] == round(topics[s["topicId"]].hours.lec * 45)
        assert s["slides"] == slides_for(topics[s["topicId"]].hours.lec)
    assert lecture_topics(sk, "нет") == []


def test_validator_accepts_good_and_names_each_problem():
    sk, _ = skeleton()
    specs = lecture_topics(sk, "m1")
    ok = {"lectures": [lecture_for(s) for s in specs]}
    assert check_lectures(ok, specs) == []

    def errs(**over):
        data = {"lectures": [lecture_for(specs[0], **over)] + [lecture_for(s) for s in specs[1:]]}
        return check_lectures(data, specs)

    assert any("Нет лекции" in e for e in check_lectures({"lectures": []}, specs))
    assert any("неизвестной темы" in e for e in check_lectures({"lectures": ok["lectures"] + [{"topicId": "zz"}]}, specs))
    assert any("доли этапов дают 80%" in e for e in errs(plan=plan((10, 40, 20, 10))))
    assert any("от 3 до 6" in e for e in errs(plan=plan((50, 50))))
    assert any("слайдов 1" in e for e in errs(slides=[slide("title")]))
    s = lecture_for(specs[0])["slides"]
    s[1] = slide(title="")
    assert any("пустой заголовок" in e for e in errs(slides=s))
    s[1] = slide(title="я" * 81)
    assert any("заголовок длиннее" in e for e in errs(slides=s))
    s[1] = slide(bullets=["а"] * 7)
    assert any("не больше 6" in e for e in errs(slides=s))
    s[1] = slide(bullets=["а" * 181])
    assert any("пункт длиннее" in e for e in errs(slides=s))
    s[1] = slide(code="print(1)")
    assert any("только на слайде kind=code" in e for e in errs(slides=s))
    s[1] = slide("code", code="\n".join(["x"] * 16))
    assert any("больше 15 строк" in e for e in errs(slides=s))
    s[1] = slide("code", code="x" * 91)
    assert any("строка кода длиннее" in e for e in errs(slides=s))
    s[1] = slide("poem")
    assert any("kind должен быть" in e for e in errs(slides=s))
    s[1] = slide(oids=("Нет",))
    assert any("outcomeIds должен быть" in e for e in errs(slides=s))
    only = [slide("title", oids=()) for _ in range(specs[0]["slides"])]
    assert any("не раскрыт ни одним слайдом" in e for e in errs(slides=only))


def test_build_lectures_retries_with_errors_then_succeeds():
    sk, req = skeleton()
    specs = lecture_topics(sk, "m1")
    bad = json.dumps({"lectures": [lecture_for(s, plan=plan((10, 10, 10))) for s in specs]}, ensure_ascii=False)
    backend = FakeBackend([bad, good_reply(specs)])
    res = build_lectures(LLMClient(backend), sk, req, "m1")
    assert res["ok"] and res["attempts"] == 2 and len(backend.calls) == 2
    assert "доли этапов дают 30%" in backend.calls[1]["messages"][1]["content"]
    for lec, s in zip(res["lectures"], specs):
        assert sum(p["minutes"] for p in lec["plan"]) == s["minutes"] == lec["minutes"]
        assert lec["provenance"] == "model"
    assert backend.calls[0]["model"] == "GigaChat/GigaChat-3-Pro" and backend.calls[0]["json_mode"]


def test_build_lectures_reports_unfixable_errors_but_keeps_content():
    sk, req = skeleton()
    specs = lecture_topics(sk, "m1")
    bad = json.dumps({"lectures": [lecture_for(s, plan=plan((10, 10, 10))) for s in specs]}, ensure_ascii=False)
    res = build_lectures(LLMClient(FakeBackend([bad, bad, bad])), sk, req, "m1")
    assert not res["ok"] and res["errors"] and res["lectures"]


def test_module_without_lecture_hours_makes_no_call():
    sk, req = skeleton()
    for t in sk.modules[1].topics:
        t.hours.pr += t.hours.lec
        t.hours.lec = 0
    backend = FakeBackend([])
    res = build_lectures(LLMClient(backend), sk, req, "m2")
    assert not res["ok"] and res["lectures"] == [] and backend.calls == []


def test_pptx_has_all_slides_notes_and_opens():
    sk, req = skeleton()
    specs = lecture_topics(sk, "m1")
    data = json.loads(good_reply(specs))
    data["lectures"][0]["slides"][1] = slide("code", code="print('привет')", bullets=[])
    res = build_lectures(LLMClient(FakeBackend([json.dumps(data, ensure_ascii=False)])), sk, req, "m1")
    prs = Presentation(BytesIO(build_pptx(sk, req, res)))
    expected = 1 + 2 * len(res["lectures"]) + sum(len(l["slides"]) for l in res["lectures"]) + 1
    assert len(prs.slides) == expected
    assert prs.slide_width > prs.slide_height
    last = list(prs.slides)[-1]
    assert "Черновик агента" in "".join(sh.text_frame.text for sh in last.shapes if sh.has_text_frame)
    assert "План лекции" in list(prs.slides)[1].notes_slide.notes_text_frame.text
    assert list(prs.slides)[3].notes_slide.notes_text_frame.text == "Заметка"
    text = " ".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    assert "print('привет')" in text


def test_code_on_a_middle_content_slide_becomes_a_code_slide():
    sk, req = skeleton()
    specs = lecture_topics(sk, "m1")
    data = json.loads(good_reply(specs))
    for lec in data["lectures"]:
        mid = lec["slides"][1]
        mid["kind"], mid["code"] = "content", "print('Привет')"
        lec["slides"][-1]["code"] = "x = 1"  # на последнем слайде код остаётся ошибкой
    res = build_lectures(LLMClient(FakeBackend([json.dumps(data, ensure_ascii=False)] * 3)), sk, req, "m1")
    assert all(any("код допустим только" in e for e in [err]) for err in res["errors"])
    assert not any("слайд 2: код допустим" in e for e in res["errors"])
