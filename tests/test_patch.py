import copy

from app.validators.patch import validate_skeleton_payload

from test_validators import base


def check(mutate):
    d = copy.deepcopy(base())
    mutate(d)
    return validate_skeleton_payload(d)


def test_valid_payload_passes():
    assert validate_skeleton_payload(base()) is None


def test_long_topic_title_names_the_place():
    msg = check(lambda d: d["modules"][0]["topics"][1].__setitem__("title", "я" * 301))
    assert msg == "Название темы длиннее 300 знаков (модуль 1, тема 2)"


def test_hours_out_of_range_or_fractional():
    assert check(lambda d: d["modules"][0]["topics"][0]["hours"].__setitem__("lec", -1))
    assert check(lambda d: d["modules"][0]["topics"][0]["hours"].__setitem__("lec", 1000))
    assert check(lambda d: d["modules"][0]["topics"][0]["hours"].__setitem__("lec", 1.5))


def test_goal_outcome_ids_and_counts():
    assert "Цель" in check(lambda d: d.__setitem__("goal", "ц" * 2001))
    assert "Формулировка результата" in check(lambda d: d["outcomes"][0].__setitem__("text", "ц" * 601))
    assert "идентификатор" in check(lambda d: d["outcomes"][0].__setitem__("id", "a b"))
    assert "Больше 40" in check(lambda d: d.__setitem__("outcomes", d["outcomes"] * 21))


def test_null_nan_and_missing_id_do_not_crash():
    assert check(lambda d: d.__setitem__("goal", None)) is None
    assert check(lambda d: d["outcomes"][0].__setitem__("text", 5)) == "Формулировка результата должна быть текстом"
    assert check(lambda d: d["modules"][0]["topics"][0]["hours"].__setitem__("lec", float("inf")))
    assert check(lambda d: d["modules"][0]["topics"][0]["hours"].__setitem__("lec", float("nan")))
    assert "?" in check(lambda d: (d["outcomes"][0].pop("id"), d["outcomes"][0].__setitem__("text", "я" * 601))[1])


def test_topic_limit_is_per_program():
    def many(d):
        topic = d["modules"][0]["topics"][0]
        d["modules"] = [{"id": f"m{k}", "title": "М", "plannedHours": 0, "topics": [dict(topic, id=f"t{k}-{j}") for j in range(30)]} for k in range(3)]
    assert check(many) == "Больше 60 тем"
