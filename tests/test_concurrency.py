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
    assert (tmp_path / "llm_budget.lock").exists()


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
