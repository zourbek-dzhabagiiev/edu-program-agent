import importlib.util
import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from app.config import get_settings
from app.llm import LLMClient
from app.storage.projects import ProjectStore
from app.validators.report import build_report
from fakes import FakeBackend

from test_originality import REF
from test_pipeline_steps import draft, intake_reply
from test_report import run_data

ROOT = Path(__file__).resolve().parents[1]
TEXT = "Нужна программа по Python для школьников"
posix_only = pytest.mark.skipif(os.name == "nt", reason="права файлов POSIX")


def make(tmp_path, *responses):
    backend = FakeBackend(list(responses) or [intake_reply(audience="школьники") for _ in range(10)])
    app = create_app(tmp_path, lambda usage: LLMClient(backend, usage), static_dir=tmp_path / "none", background=False)
    return app, TestClient(app)


def originality(report):
    return next(i for i in report["checklist"] if i["number"] == 9)


def test_intake_keeps_only_prints_of_reference(tmp_path):
    _, c = make(tmp_path)
    files = [("files", ("заметки.txt", REF.encode("utf-8"), "text/plain"))]
    pid = c.post("/projects", data={"text": TEXT}, files=files).json()["id"]
    folder = tmp_path / "projects" / pid / "references"
    assert not (folder / "1.txt").exists()
    fp = json.loads((folder / "1.fp.json").read_text(encoding="utf-8"))
    assert fp["version"] == 1 and fp["shingles"]
    assert json.loads((tmp_path / "projects" / pid / "references.json").read_text(encoding="utf-8"))[0]["textStored"] is False
    run, _, _ = run_data()
    run["skeleton"]["goal"] = REF
    run["references"] = [{"name": "заметки.txt", "kind": "txt", "chars": len(REF)}]
    prints = ProjectStore(tmp_path / "projects").read_reference_prints(pid)
    assert originality(build_report(run, None, None, prints))["status"] in ("warn", "error")


def test_run_writes_no_texts_and_check_still_works(tmp_path):
    _, c = make(tmp_path, intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                       attestation="зачёт", kindHint="general"), draft())
    pid = c.post("/run", json={"text": "Python для школьников", "references": [{"name": "a.txt", "text": REF}]}).json()["projectId"]
    folder = tmp_path / "projects" / pid
    assert not list(folder.rglob("*.txt"))
    assert (folder / "references" / "1.fp.json").is_file()
    assert originality(c.get(f"/projects/{pid}/report").json())["details"]


def test_old_project_text_is_read_as_print_and_kept(tmp_path):
    store = ProjectStore(tmp_path)
    (tmp_path / "abcd1234" / "references").mkdir(parents=True)
    old = tmp_path / "abcd1234" / "references" / "1.txt"
    old.write_text(REF, encoding="utf-8")
    prints = store.read_reference_prints("abcd1234")
    assert len(prints) == 1 and prints[0] and old.is_file()


@posix_only
def test_project_folder_and_files_are_private(tmp_path):
    store = ProjectStore(tmp_path)
    store.write("abcd1234", "project.json", {"a": 1})
    assert stat.S_IMODE((tmp_path / "abcd1234").stat().st_mode) == 0o700
    assert stat.S_IMODE((tmp_path / "abcd1234" / "project.json").stat().st_mode) == 0o600


def _age(path: Path, hours: float) -> None:
    t = time.time() - hours * 3600
    os.utime(path, (t, t))


def test_purge_expired_removes_old_texts_projects_and_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_RETENTION_DAYS", "1")
    monkeypatch.setenv("LLM_CACHE_TTL_HOURS", "24")
    monkeypatch.setenv("REFERENCE_TEXT_TTL_HOURS", "24")
    get_settings.cache_clear()
    app, _ = make(tmp_path)
    service = app.state.service
    root = tmp_path / "projects"
    fresh = root / "aaaa0001" / "references"
    fresh.mkdir(parents=True)
    (fresh / "1.txt").write_text("свежий", encoding="utf-8")
    (fresh / "2.txt").write_text("старый", encoding="utf-8")
    _age(fresh / "2.txt", 30)
    for pid in ("bbbb0002", "cccc0003"):
        (root / pid).mkdir()
        (root / pid / "project.json").write_text("{}", encoding="utf-8")
        _age(root / pid / "project.json", 72)
        _age(root / pid, 72)
    service.claim("cccc0003:M1")
    cache = tmp_path / "llm_cache"
    cache.mkdir()
    (cache / "old.json").write_text("{}", encoding="utf-8")
    (cache / "new.json").write_text("{}", encoding="utf-8")
    _age(cache / "old.json", 30)
    out = service.purge_expired()
    assert (fresh / "1.txt").is_file() and not (fresh / "2.txt").exists()
    assert not (root / "bbbb0002").exists() and (root / "cccc0003").is_dir()
    assert not (cache / "old.json").exists() and (cache / "new.json").is_file()
    assert out == {"texts": 1, "projects": 1, "cache": 1}


def test_purge_keeps_projects_when_retention_is_off(tmp_path):
    app, _ = make(tmp_path)
    (tmp_path / "projects" / "bbbb0002").mkdir(parents=True)
    (tmp_path / "projects" / "bbbb0002" / "project.json").write_text("{}", encoding="utf-8")
    _age(tmp_path / "projects" / "bbbb0002" / "project.json", 24 * 400)
    assert app.state.service.purge_expired()["projects"] == 0
    assert (tmp_path / "projects" / "bbbb0002").is_dir()


def test_expired_cache_entry_is_not_used(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_CACHE_TTL_HOURS", "1")
    get_settings.cache_clear()
    client = LLMClient(FakeBackend(["свежий"]), cache_dir=tmp_path)
    key = client._cache_key("GigaChat/GigaChat-3-Pro", [{"role": "user", "content": "x"}], 10, 0.2, False)
    (tmp_path / f"{key}.json").write_text(json.dumps({"text": "старый"}), encoding="utf-8")
    _age(tmp_path / f"{key}.json", 2)
    assert client._cache_read(key) is None and not (tmp_path / f"{key}.json").exists()


def test_delete_project(tmp_path):
    app, c = make(tmp_path)
    pid = c.post("/projects", json={"text": TEXT}).json()["id"]
    other = TestClient(app)
    assert other.delete(f"/projects/{pid}").status_code == 404
    r = c.delete(f"/projects/{pid}")
    assert r.status_code == 204 and not r.content
    assert not (tmp_path / "projects" / pid).exists()
    assert c.get(f"/projects/{pid}").status_code == 404


def test_delete_run_only_project(tmp_path):
    _, c = make(tmp_path, intake_reply(volume=16, audience="школьники", entryLevel="без опыта", form="очно",
                                       attestation="зачёт", kindHint="general"), draft())
    pid = c.post("/run", json={"text": "Python для школьников"}).json()["projectId"]
    assert c.delete(f"/projects/{pid}").status_code == 204
    assert not (tmp_path / "projects" / pid).exists()


def test_delete_running_project_conflicts(tmp_path):
    app, c = make(tmp_path)
    pid = c.post("/projects", json={"text": TEXT}).json()["id"]
    app.state.service._update(pid, lambda p: p.update({"running": True}))
    app.state.service.claim(pid)
    r = c.delete(f"/projects/{pid}")
    assert r.status_code == 409 and "дождитесь" in r.json()["message"]
    assert (tmp_path / "projects" / pid).is_dir()


def test_delete_needs_token(tmp_path, monkeypatch):
    monkeypatch.setenv("API_TOKEN", "secret")
    get_settings.cache_clear()
    _, c = make(tmp_path)
    pid = c.post("/projects", json={"text": TEXT}, headers={"Authorization": "Bearer secret"}).json()["id"]
    assert c.delete(f"/projects/{pid}").status_code == 401
    assert c.delete(f"/projects/{pid}", headers={"Authorization": "Bearer secret"}).status_code == 204


def _seal_module():
    spec = importlib.util.spec_from_file_location("seal_references", ROOT / "scripts" / "seal_references.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _old_project(root: Path, pid: str) -> Path:
    refs = root / pid / "references"
    refs.mkdir(parents=True)
    (refs / "1.txt").write_text(REF, encoding="utf-8")
    (root / pid / "references.json").write_text(json.dumps([{"name": "a.txt"}]), encoding="utf-8")
    return refs


def test_seal_references_script(tmp_path, capsys):
    seal = _seal_module()
    a, b = _old_project(tmp_path, "aaaa0001"), _old_project(tmp_path, "bbbb0002")
    seal.main(["--root", str(tmp_path), "--dry-run"])
    assert (a / "1.txt").is_file() and not (a / "1.fp.json").exists()
    seal.main(["--root", str(tmp_path)])
    for refs in (a, b):
        assert not (refs / "1.txt").exists() and (refs / "1.fp.json").is_file()
        assert json.loads((refs.parent / "references.json").read_text(encoding="utf-8"))[0]["textStored"] is False
    assert "Проектов: 2, удалено текстов: 2" in capsys.readouterr().out
