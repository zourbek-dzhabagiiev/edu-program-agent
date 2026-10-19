import json

import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from app.config import get_settings
from app.llm import LLMClient
from fakes import FakeBackend

from test_pipeline_steps import draft, intake_reply

TEXT = "Нужна программа по Python для школьников"


def make(tmp_path, *responses):
    # без заготовленных ответов модель отвечает приёмом: хватает на проекты, которым нужен только шаг «Приём»
    backend = FakeBackend(list(responses) or [intake_reply(audience="школьники") for _ in range(20)])
    app = create_app(tmp_path, lambda usage: LLMClient(backend, usage), static_dir=tmp_path / "none", background=False)
    return app


def client(app):
    return TestClient(app)


def test_cookie_is_set_once_with_flags(tmp_path):
    c = client(make(tmp_path))
    r = c.get("/health")
    header = r.headers["set-cookie"]
    assert "owner=" in header and "HttpOnly" in header and "SameSite=lax" in header.replace("Lax", "lax")
    assert "Max-Age=2592000" in header
    first = c.cookies.get("owner")
    assert len(first) == 32
    assert "set-cookie" not in c.get("/health").headers
    assert c.cookies.get("owner") == first


def test_secure_flag_follows_https(tmp_path):
    c = client(make(tmp_path))
    r = c.get("/health", headers={"X-Forwarded-Proto": "https"})
    assert "Secure" in r.headers["set-cookie"]


def test_other_owner_does_not_see_project(tmp_path):
    app = make(tmp_path)
    a, b = client(app), client(app)
    pid = a.post("/projects", json={"text": TEXT}).json()["id"]
    assert [p["id"] for p in a.get("/projects").json()] == [pid]
    assert b.get("/projects").json() == []
    for path in (f"/projects/{pid}", f"/projects/{pid}/checks", f"/projects/{pid}/report",
                 f"/projects/{pid}/export/json", f"/projects/{pid}/export/docx", f"/projects/{pid}/lectures", f"/projects/{pid}/competency-map"):
        r = b.get(path)
        assert r.status_code == 404 and r.json()["error"] == "not_found", path
    assert b.post(f"/projects/{pid}/retry").status_code == 404
    assert b.post(f"/projects/{pid}/answers", json={"skip": True}).status_code == 404
    assert a.get(f"/projects/{pid}").status_code == 200


def test_run_project_belongs_to_creator(tmp_path):
    app = make(tmp_path, intake_reply(audience="школьники"), draft())
    a, b = client(app), client(app)
    pid = a.post("/run", json={"text": TEXT}).json()["projectId"]
    assert a.get(f"/projects/{pid}/export/json").status_code == 200
    assert b.get(f"/projects/{pid}/export/json").status_code == 404


def test_legacy_project_without_owner_is_visible_to_everyone(tmp_path):
    app = make(tmp_path)
    a, b = client(app), client(app)
    pid = a.post("/projects", json={"text": TEXT}).json()["id"]
    (tmp_path / "projects" / pid / "owner.json").unlink()
    assert [p["id"] for p in b.get("/projects").json()] == [pid]
    assert b.get(f"/projects/{pid}").status_code == 200


def test_forged_cookie_value_is_replaced(tmp_path):
    c = client(make(tmp_path))
    c.cookies.set("owner", "not-hex")
    r = c.get("/health")
    assert "owner=" in r.headers["set-cookie"]


def test_token_protects_mutating_routes(tmp_path, monkeypatch):
    monkeypatch.setenv("API_TOKEN", "secret")
    get_settings.cache_clear()
    c = client(make(tmp_path))
    r = c.post("/projects", json={"text": TEXT})
    assert r.status_code == 401 and r.json()["error"] == "unauthorized"
    assert c.post("/run", json={"text": TEXT}).status_code == 401
    assert c.post("/projects", json={"text": TEXT}, headers={"Authorization": "Bearer wrong"}).status_code == 401
    ok = c.post("/projects", json={"text": TEXT}, headers={"Authorization": "Bearer secret"})
    assert ok.status_code == 200
    assert c.get("/health").status_code == 200
    assert c.get("/projects").status_code == 200


def test_no_token_means_open(tmp_path):
    c = client(make(tmp_path))
    assert c.post("/projects", json={"text": TEXT}).status_code == 200


def test_rate_limit_is_off_by_default(tmp_path):
    c = client(make(tmp_path))
    for _ in range(15):
        assert c.post("/projects", json={"text": TEXT}).status_code == 200


def test_rate_limit_on_eleventh_project(tmp_path, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_HOUR", "10")
    get_settings.cache_clear()
    c = client(make(tmp_path))
    for _ in range(10):
        assert c.post("/projects", json={"text": TEXT}).status_code == 200
    r = c.post("/projects", json={"text": TEXT})
    assert r.status_code == 429 and r.json()["error"] == "rate_limited"
    assert "Слишком много запусков" in r.json()["message"]
    assert c.get("/projects").status_code == 200


def test_rate_limit_counts_run_together_with_projects(tmp_path, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_HOUR", "2")
    get_settings.cache_clear()
    c = client(make(tmp_path, intake_reply(audience="школьники"), intake_reply(audience="школьники"), draft()))
    assert c.post("/projects", json={"text": TEXT}).status_code == 200
    assert c.post("/run", json={"text": TEXT}).status_code == 200
    assert c.post("/run", json={"text": TEXT}).status_code == 429


def test_rate_limit_is_per_address_from_forwarded_for(tmp_path, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_HOUR", "1")
    get_settings.cache_clear()
    c = client(make(tmp_path))
    h1, h2 = {"X-Forwarded-For": "1.1.1.1, 10.0.0.1"}, {"X-Forwarded-For": "2.2.2.2"}
    assert c.post("/projects", json={"text": TEXT}, headers=h1).status_code == 200
    assert c.post("/projects", json={"text": TEXT}, headers=h1).status_code == 429
    assert c.post("/projects", json={"text": TEXT}, headers=h2).status_code == 200


def test_rate_limit_window_expires():
    from app.api.access import RateLimiter

    now = [1000.0]
    rl = RateLimiter(2, 3600, clock=lambda: now[0])
    assert rl.allow("a") and rl.allow("a") and not rl.allow("a")
    now[0] += 3601
    assert rl.allow("a")
    assert "a" in rl._hits and len(rl._hits["a"]) == 1
