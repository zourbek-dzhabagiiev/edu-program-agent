import json

import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from app.api.access import ACCESS_MAX_AGE, access_cookie_ok, make_access_cookie, secret_key, sign, unsign
from app.config import ConfigError, get_settings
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
    owner, _, mac = first.partition(".")
    assert len(owner) == 32 and len(mac) == 32
    assert "set-cookie" not in c.get("/health").headers
    assert c.cookies.get("owner") == first


def test_secure_flag_follows_https_only_behind_trusted_proxy(tmp_path, monkeypatch):
    c = client(make(tmp_path))
    assert "Secure" not in c.get("/health", headers={"X-Forwarded-Proto": "https"}).headers["set-cookie"]
    monkeypatch.setenv("TRUST_PROXY", "1")
    get_settings.cache_clear()
    c2 = client(make(tmp_path))
    assert "Secure" in c2.get("/health", headers={"X-Forwarded-Proto": "https"}).headers["set-cookie"]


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


def test_legacy_project_without_owner_is_hidden(tmp_path):
    app = make(tmp_path)
    a, b = client(app), client(app)
    pid = a.post("/projects", json={"text": TEXT}).json()["id"]
    (tmp_path / "projects" / pid / "owner.json").unlink()
    assert b.get("/projects").json() == [] and a.get("/projects").json() == []
    assert b.get(f"/projects/{pid}").status_code == 404 and a.get(f"/projects/{pid}").status_code == 404


def test_legacy_project_is_visible_when_public(tmp_path, monkeypatch):
    monkeypatch.setenv("LEGACY_PROJECTS_PUBLIC", "1")
    get_settings.cache_clear()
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


def closed(tmp_path, monkeypatch):
    monkeypatch.setenv("API_TOKEN", "secret")
    get_settings.cache_clear()
    return client(make(tmp_path))


def test_closed_mode_guards_every_project_and_run_route(tmp_path, monkeypatch):
    c = closed(tmp_path, monkeypatch)
    for method, path in (("GET", "/projects"), ("POST", "/projects"), ("POST", "/run"), ("GET", "/projects/abc")):
        r = c.request(method, path, json={"text": TEXT} if method == "POST" else None)
        assert r.status_code == 401 and r.json()["error"] == "unauthorized", (method, path)
    assert c.get("/projects", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert c.get("/projects", headers={"Authorization": "Bearer secret"}).status_code == 200
    assert c.post("/projects", json={"text": TEXT}, headers={"Authorization": "Bearer secret"}).status_code == 200
    assert c.get("/health").status_code == 200
    assert c.get("/auth/status").status_code == 200


def test_login_cookie_opens_projects(tmp_path, monkeypatch):
    c = closed(tmp_path, monkeypatch)
    assert c.get("/auth/status").json() == {"required": True, "ok": False}
    bad = c.post("/auth/login", json={"token": "nope"})
    assert bad.status_code == 401 and bad.json()["message"] == "Ключ не подошёл"
    assert c.get("/projects").status_code == 401
    good = c.post("/auth/login", json={"token": "secret"})
    assert good.status_code == 200 and good.json() == {"ok": True}
    assert "access=" in good.headers["set-cookie"] and "HttpOnly" in good.headers["set-cookie"]
    assert c.get("/projects").status_code == 200
    assert c.get("/auth/status").json() == {"required": True, "ok": True}
    c.post("/auth/logout")
    assert c.get("/projects").status_code == 401


def test_forged_and_expired_access_cookie_is_rejected(tmp_path, monkeypatch):
    c = closed(tmp_path, monkeypatch)
    c.cookies.set("access", "access:99999999999.0000000000000000000000000000000f")
    assert c.get("/projects").status_code == 401
    key = secret_key(tmp_path)
    assert not access_cookie_ok(make_access_cookie(key, now=0), key, now=ACCESS_MAX_AGE + 1)
    assert access_cookie_ok(make_access_cookie(key, now=0), key, now=ACCESS_MAX_AGE - 1)
    c.cookies.set("access", make_access_cookie(key))
    assert c.get("/projects").status_code == 200


def test_login_attempts_are_limited(tmp_path, monkeypatch):
    c = closed(tmp_path, monkeypatch)
    for _ in range(20):
        assert c.post("/auth/login", json={"token": "nope"}).status_code == 401
    assert c.post("/auth/login", json={"token": "secret"}).status_code == 429


def test_login_without_token_is_noop(tmp_path):
    c = client(make(tmp_path))
    assert c.get("/auth/status").json() == {"required": False, "ok": True}
    assert c.post("/auth/login", json={"token": ""}).json() == {"ok": True}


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
    monkeypatch.setenv("TRUST_PROXY", "1")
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


def test_cookie_is_signed_and_forged_signature_is_replaced(tmp_path):
    app = make(tmp_path)
    a, b = client(app), client(app)
    pid = a.post("/projects", json={"text": TEXT}).json()["id"]
    owner = a.cookies.get("owner").split(".")[0]
    b.cookies.set("owner", owner + "." + "0" * 32)
    r = b.get("/projects")
    fresh = r.headers["set-cookie"].split("owner=")[1].split(";")[0]
    assert fresh.split(".")[0] != owner and not fresh.endswith("0" * 32)
    assert r.json() == [] and b.get(f"/projects/{pid}").status_code == 404


def test_unsigned_legacy_cookie_keeps_owner_and_is_signed(tmp_path):
    app = make(tmp_path)
    a = client(app)
    pid = a.post("/projects", json={"text": TEXT}).json()["id"]
    owner = a.cookies.get("owner").split(".")[0]
    old = client(app)
    old.cookies.set("owner", owner)
    r = old.get(f"/projects/{pid}")
    assert r.status_code == 200
    assert f"owner={owner}." in r.headers["set-cookie"]


def test_secret_key_file_is_private_and_stable(tmp_path):
    make(tmp_path)
    path = tmp_path / "secret_key"
    first = path.read_text()
    assert len(first) == 64 and path.stat().st_mode & 0o777 == 0o600
    make(tmp_path)
    assert path.read_text() == first
    assert secret_key(tmp_path) == first.encode()


def test_secret_key_setting_wins_and_is_validated(tmp_path, monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "x" * 40)
    get_settings.cache_clear()
    make(tmp_path)
    assert not (tmp_path / "secret_key").exists()
    monkeypatch.setenv("SECRET_KEY", "short")
    get_settings.cache_clear()
    with pytest.raises(ConfigError):
        get_settings()


def test_sign_roundtrip():
    key = b"k" * 32
    assert unsign(sign("abc", key), key) == "abc"
    assert unsign(sign("abc", key), b"z" * 32) is None
    assert unsign("abc", key) is None and unsign(None, key) is None


def test_proxy_header_is_ignored_unless_trusted(tmp_path, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_HOUR", "2")
    get_settings.cache_clear()
    c = client(make(tmp_path))
    for i in range(2):
        assert c.post("/projects", json={"text": TEXT}, headers={"X-Forwarded-For": f"1.1.1.{i}"}).status_code == 200
    assert c.post("/projects", json={"text": TEXT}, headers={"X-Forwarded-For": "9.9.9.9"}).status_code == 429
    monkeypatch.setenv("TRUST_PROXY", "1")
    get_settings.cache_clear()
    c2 = client(make(tmp_path))
    assert c2.post("/projects", json={"text": TEXT}, headers={"X-Forwarded-For": "2.2.2.2, 10.0.0.1"}).status_code == 200
    assert c2.post("/projects", json={"text": TEXT}, headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 200
    assert c2.post("/projects", json={"text": TEXT}, headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 429
    assert c2.post("/projects", json={"text": TEXT}, headers={"X-Forwarded-For": "3.3.3.3"}).status_code == 200


def test_security_headers(tmp_path):
    c = client(make(tmp_path))
    r = c.get("/projects")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "same-origin"
    assert r.headers["cache-control"] == "no-store"
    assert "x-frame-options" not in r.headers
