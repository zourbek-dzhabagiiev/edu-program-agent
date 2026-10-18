from app.models import Skeleton
from app.validators import check_skeleton, error_messages, errors_of


def base():
    return {
        "goal": "g",
        "outcomes": [
            {"id": "Зн1", "kind": "knowledge", "text": "a"},
            {"id": "У1", "kind": "ability", "text": "b"},
        ],
        "modules": [
            {
                "id": "m1",
                "title": "Модуль 1. Тест",
                "plannedHours": 12,
                "topics": [
                    {"id": "t1", "title": "T1", "hours": {"lec": 2, "pr": 4, "lab": 0, "srs": 2}, "outcomeIds": ["Зн1"]},
                    {"id": "t2", "title": "T2", "hours": {"lec": 1, "pr": 2, "lab": 0, "srs": 1}, "outcomeIds": ["У1"]},
                ],
            }
        ],
        "attestation": {"form": "Зачёт", "hours": 2},
    }


def codes(c):
    return [i.code for i in c.issues]


def test_accepts_consistent_skeleton():
    c = check_skeleton(Skeleton.from_dict(base()), 14)
    assert errors_of(c) == []
    assert c.sum == 14
    assert (c.covered, c.total_outcomes) == (2, 2)


def test_module_and_total_mismatch():
    d = base()
    d["modules"][0]["topics"][1]["hours"]["pr"] = 4
    c = check_skeleton(Skeleton.from_dict(d), 14)
    assert "hours.module" in codes(c) and "hours.total" in codes(c)
    assert "дают 14 ч вместо 12 ч" in c.issues[0].message


def test_uncovered_outcome_and_topic_without_outcomes():
    d = base()
    d["modules"][0]["topics"][1]["outcomeIds"] = []
    c = check_skeleton(Skeleton.from_dict(d), 14)
    assert "coverage.outcome" in codes(c) and "coverage.topic" in codes(c)
    assert c.covered == 1
    assert [i.severity for i in c.issues if i.code == "coverage.topic"] == ["warn"]


def test_practice_constraint():
    c = check_skeleton(Skeleton.from_dict(base()), 14, min_practice_hours=8)
    assert "constraint.practice" in codes(c)
    assert c.practice == 6


def test_empty_negative_and_unknown_reference():
    d = base()
    d["modules"][0]["topics"][0]["hours"] = {"lec": 0, "pr": 0, "lab": 0, "srs": 0}
    d["modules"][0]["topics"][1]["hours"]["lec"] = -1
    d["modules"][0]["topics"][1]["outcomeIds"] = ["У1", "Х9"]
    got = codes(check_skeleton(Skeleton.from_dict(d), 14))
    assert "hours.empty-topic" in got and "hours.negative" in got and "ref.unknown-outcome" in got


def test_duplicate_outcome_ids():
    d = base()
    d["outcomes"].append({"id": "Зн1", "kind": "knowledge", "text": "c"})
    assert "ref.duplicate-id" in codes(check_skeleton(Skeleton.from_dict(d), 14))


def test_roundtrip_and_api_shape():
    d = base()
    once = Skeleton.from_dict(d).to_dict()
    assert once["goal"] == d["goal"] and once["modules"][0]["topics"][0]["hours"] == d["modules"][0]["topics"][0]["hours"]
    assert Skeleton.from_dict(once).to_dict() == once and once["goalProvenance"] == "model"
    out = check_skeleton(Skeleton.from_dict(d), 14).to_dict()
    assert out["totals"]["modules"] == {"m1": 12} and out["coverage"] == {"covered": 2, "total": 2}


def test_error_messages_for_retry():
    d = base()
    d["attestation"]["hours"] = 4
    assert error_messages(check_skeleton(Skeleton.from_dict(d), 14)) == [
        "Модули и аттестация вместе дают 16 ч при запрошенных 14 ч."
    ]
