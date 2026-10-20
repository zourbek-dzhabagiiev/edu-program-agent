from __future__ import annotations

import json
import threading
from pathlib import Path

from app.api.projects import ProjectService
from app.llm.usage import DailyBudget
from app.storage.files import atomic_write_json
from app.storage.projects import ProjectStore


def test_parallel_writes_keep_file_valid(tmp_path: Path):
    store = ProjectStore(tmp_path)
    errors = []

    def writer(n: int) -> None:
        try:
            for i in range(50):
                store.write("abcd1234", "project.json", {"writer": n, "i": i, "pad": "я" * 500})
                json.loads((tmp_path / "abcd1234" / "project.json").read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert sorted(p.name for p in (tmp_path / "abcd1234").iterdir()) == ["project.json"]


def test_atomic_write_cleans_up_on_error(tmp_path: Path):
    path = tmp_path / "x.json"
    try:
        atomic_write_json(path, {"bad": object()})
    except TypeError:
        pass
    assert list(tmp_path.iterdir()) == []


def test_budget_instances_share_lock(tmp_path: Path):
    path = tmp_path / "llm_budget.json"

    def spend() -> None:
        budget = DailyBudget(path)
        for _ in range(100):
            budget.add(0.01)

    threads = [threading.Thread(target=spend) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert DailyBudget(path).spent() == 10.0
    assert (tmp_path / "llm_budget.json.lock").exists()


def test_second_heavy_step_waits_for_first(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("MAX_HEAVY_STEPS", "1")
    service = ProjectService(ProjectStore(tmp_path), lambda pid, tag: None, background=False)
    events = []
    first_in = threading.Event()
    release_first = threading.Event()

    def first() -> None:
        with service.heavy_slot():
            events.append("first start")
            first_in.set()
            release_first.wait(1)
            events.append("first end")

    def second() -> None:
        with service.heavy_slot():
            events.append("second start")

    t1 = threading.Thread(target=first)
    t1.start()
    assert first_in.wait(1)
    t2 = threading.Thread(target=second)
    t2.start()
    t2.join(0.2)
    assert t2.is_alive()
    release_first.set()
    t1.join(1)
    t2.join(1)
    assert events == ["first start", "first end", "second start"]


def test_queued_flag_set_while_waiting(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("MAX_HEAVY_STEPS", "1")
    store = ProjectStore(tmp_path)
    store.write("abcd1234", "project.json", {"running": True, "queued": False})
    service = ProjectService(store, lambda pid, tag: None, background=False)
    seen = []
    holder_in = threading.Event()
    release = threading.Event()

    def holder() -> None:
        with service.heavy_slot():
            holder_in.set()
            release.wait(1)

    def waiter() -> None:
        with service.heavy_slot("abcd1234", timeout=60):
            seen.append(store.read("abcd1234", "project.json")["queued"])

    t1 = threading.Thread(target=holder)
    t1.start()
    assert holder_in.wait(1)
    t2 = threading.Thread(target=waiter)
    t2.start()
    for _ in range(100):
        if store.read("abcd1234", "project.json")["queued"]:
            break
        threading.Event().wait(0.01)
    assert store.read("abcd1234", "project.json")["queued"] is True
    release.set()
    t1.join(1)
    t2.join(1)
    assert seen == [False]


def test_claim_is_exclusive(tmp_path: Path):
    service = ProjectService(ProjectStore(tmp_path), lambda pid, tag: None, background=False)
    assert service.claim("abcd1234#assessment") is True
    assert service.claim("abcd1234#assessment") is False
    service.release("abcd1234#assessment")
    assert service.claim("abcd1234#assessment") is True


# --- общий журнал расхода, история правок, блокировки комплекта, понятные ошибки ---

def _record(i: int = 0):
    from app.llm.usage import UsageRecord

    return UsageRecord(f"step{i % 3}", "GigaChat/GigaChat-3-Pro", 100, 50, 0.01, False)


def test_usage_log_keeps_every_call_from_parallel_sessions(tmp_path: Path):
    from app.llm.usage import UsageTracker

    path = tmp_path / "usage.json"
    trackers = [UsageTracker(path, f"s{n}") for n in range(8)]

    def work(t) -> None:
        for i in range(25):
            t.add(_record(i))

    threads = [threading.Thread(target=work, args=(t,)) for t in trackers]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert len(data["calls"]) == 200 and data["total"]["calls"] == 200
    assert data["total"]["cost_rub"] == 2.0
    assert all(t.summary()["total"]["calls"] == 25 for t in trackers)
    assert sorted(data["by_session"]) == [f"s{n}" for n in range(8)]
    assert UsageTracker.read_file(path)["total"]["calls"] == 200


def test_second_tracker_does_not_erase_first(tmp_path: Path):
    from app.llm.usage import UsageTracker

    path = tmp_path / "usage.json"
    first, second = UsageTracker(path, "first"), UsageTracker(path, "second")
    first.add(_record())
    second.add(_record())
    first.add(_record())
    data = json.loads(path.read_text(encoding="utf-8"))
    assert [c["session"] for c in data["calls"]] == ["first", "second", "first"]


def test_run_and_assessment_share_one_usage_log(tmp_path):
    from test_api import make as make_api
    from test_assessment import M1, M2, OK, reply
    from test_pipeline_steps import draft, intake_reply

    c, _ = make_api(tmp_path, intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                           attestation="защита проекта", kindHint="general"), draft(), reply(M1), OK, reply(M2), OK)
    pid = c.post("/run", json={"text": "Общеразвивающая программа для школьников, 16 часов"}).json()["projectId"]
    assert c.post(f"/projects/{pid}/assessment").status_code == 200
    data = json.loads((tmp_path / "projects" / pid / "usage.json").read_text(encoding="utf-8"))
    assert set(data["by_session"]) == {"run", "assessment"}
    assert not list((tmp_path / "projects" / pid).glob("usage_*.json"))


def test_assessment_endpoint_refuses_projects_from_the_interface(tmp_path):
    from test_lectures_api import make as make_lec
    from test_pipeline_steps import draft, intake_reply
    from test_projects_api import started

    c, _ = make_lec(tmp_path, intake_reply(audience="школьники"), draft())
    from test_projects_api import ANSWERS, started

    pid, _ = started(c)
    c.post(f"/projects/{pid}/answers", json={"params": {"audience": "школьники", "volume": 16}, "answers": ANSWERS, "skip": False})
    r = c.post(f"/projects/{pid}/assessment")
    assert r.status_code == 409 and "экране комплекта" in r.json()["message"]


def test_history_numbers_are_max_plus_one_and_unique(tmp_path):
    from test_lectures_api import make as make_lec
    from test_pipeline_steps import draft, intake_reply

    svc = ProjectService(ProjectStore(tmp_path), lambda *a: None, background=False)
    svc.store.dir("abcd1234")
    numbers = []
    threads = [threading.Thread(target=lambda: numbers.append(svc._save_history("abcd1234", "task", "m1-z1", {"x": 1}))) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(numbers) == list(range(1, 11))
    (tmp_path / "abcd1234" / "history" / "task_m1-z1_2.json").unlink()
    assert svc._save_history("abcd1234", "task", "m1-z1", {"x": 1}) == 11


def _capture_service(monkeypatch):
    found = []
    orig = ProjectService.__init__

    def init(self, *a, **k):
        orig(self, *a, **k)
        found.append(self)

    monkeypatch.setattr(ProjectService, "__init__", init)
    return found


def test_revert_and_lecture_regeneration_refuse_when_part_is_busy(tmp_path, monkeypatch):
    from test_assessment import reply, task
    from test_regenerate import ready, regen

    found = _capture_service(monkeypatch)
    c, backend, pid, _ = ready(tmp_path)
    svc = found[-1]
    backend._responses.append(reply({"questions": [], "tasks": [task(["Зн1"])]}))
    assert regen(c, pid, "task", "m1-z1", "Проще").status_code == 200
    body = {"target": {"kind": "task", "id": "m1-z1"}, "version": 1}
    assert svc.claim(f"{pid}#regen")
    assert c.post(f"/projects/{pid}/revert", json=body).status_code == 409
    svc.release(f"{pid}#regen")
    assert c.post(f"/projects/{pid}/revert", json=body).status_code == 200
    assert not svc._active
    assert svc.claim(f"{pid}:m1")
    r = regen(c, pid, "lectures", "m1", "")
    assert r.status_code == 409 and "другая правка" in r.json()["message"]
    assert f"{pid}#regen" not in svc._active


def test_unexpected_step_error_hides_details_and_gives_reference(tmp_path):
    from fakes import FakeBackend
    from test_errors import make as make_err
    from test_projects_api import started

    app, c = make_err(tmp_path, FakeBackend([RuntimeError("boom")]))
    pid, p = started(c)
    err = c.get(f"/projects/{pid}").json()["error"]
    assert "номер обращения" in err and "RuntimeError(" not in err and "boom" not in err


def test_bad_skeleton_message_has_no_repr(tmp_path):
    from test_lectures_api import make as make_lec
    from test_pipeline_steps import draft, intake_reply
    from test_projects_api import ANSWERS, started

    c, _ = make_lec(tmp_path, intake_reply(audience="школьники"), draft())
    pid, _ = started(c)
    c.post(f"/projects/{pid}/answers", json={"params": {"audience": "школьники", "volume": 16}, "answers": ANSWERS, "skip": False})
    r = c.patch(f"/projects/{pid}/skeleton", json={"outcomes": [{"kind": "знание"}]})
    assert r.status_code == 422 and "KeyError" not in r.text and "«id»" in r.json()["message"]


def test_extras_failure_is_recorded_not_swallowed(tmp_path, monkeypatch):
    from app.config import get_settings
    from app.validators import sources
    from test_assessment import M1, M2, OK, reply
    from test_lectures import good_reply
    from test_lectures_api import make as make_lec, specs
    from test_pipeline_steps import draft, intake_reply
    from test_projects_api import ANSWERS, started

    monkeypatch.setenv("ASSESSMENT_EXTRAS", "1")
    get_settings.cache_clear()
    monkeypatch.setattr(sources, "http_status", lambda url: 200)
    c, backend = make_lec(tmp_path, intake_reply(audience="школьники"), draft())
    pid, _ = started(c)
    p = c.post(f"/projects/{pid}/answers", json={"params": {"audience": "школьники", "volume": 16}, "answers": ANSWERS, "skip": False}).json()
    backend._responses.extend([reply(M1), OK, reply(M2), OK, good_reply(specs(p["skeleton"], "m1"))])
    done = c.post(f"/projects/{pid}/approve", json={"acceptIssues": False}).json()
    assert done["stage"] == "check"
    kit = c.get(f"/projects/{pid}/kit").json()
    assert {e["part"] for e in kit["extrasErrors"]} == {"workprograms", "literature", "context"}
    assert all("AssertionError" not in e["message"] and "номер обращения" in e["message"] for e in kit["extrasErrors"])
    item = {i["number"]: i for i in done["report"]["fullReport"]["checklist"]}[3]
    assert item["details"]["extras"]["errors"] == kit["extrasErrors"]


def test_new_lectures_enter_the_workprogram(tmp_path, monkeypatch):
    from test_lectures_api import approved_project, make as make_lec, specs
    from test_lectures import good_reply
    from test_pipeline_steps import draft, intake_reply

    c, backend = make_lec(tmp_path, intake_reply(audience="школьники"), draft())
    pid, p = approved_project(c, backend)
    path = tmp_path / "projects" / pid / "assessment.json"
    kit = json.loads(path.read_text(encoding="utf-8"))
    topics = [t for t in p["skeleton"]["modules"][1]["topics"]]
    kit["workprograms"] = {"modules": [{"moduleId": "m2", "topics": [{"topicId": t["id"]} for t in topics]}]}
    path.write_text(json.dumps(kit, ensure_ascii=False), encoding="utf-8")
    assert specs(p["skeleton"], "m2")
    backend._responses.append(good_reply(specs(p["skeleton"], "m2")))
    c.post(f"/projects/{pid}/lectures", json={"moduleId": "m2"})
    kit = json.loads(path.read_text(encoding="utf-8"))
    assert all("lecturePlan" in t for t in kit["workprograms"]["modules"][0]["topics"])


def test_locked_uses_msvcrt_without_fcntl(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from app.storage import files

    calls = []
    fake = SimpleNamespace(LK_LOCK=1, LK_UNLCK=2, locking=lambda fd, mode, n: calls.append((mode, n)))
    monkeypatch.setattr(files, "fcntl", None)
    monkeypatch.setattr(files, "msvcrt", fake)
    with files.locked(tmp_path / "x.json"):
        assert calls == [(1, 1)]
    assert calls == [(1, 1), (2, 1)]
