from app.api.app import create_app

ROUTES = [
    ("DELETE", "/projects/{project_id}"),
    ("GET", "/auth/status"),
    ("GET", "/health"),
    ("GET", "/projects"),
    ("GET", "/projects/{project_id}"),
    ("GET", "/projects/{project_id}/checks"),
    ("GET", "/projects/{project_id}/competency-map"),
    ("GET", "/projects/{project_id}/events"),
    ("GET", "/projects/{project_id}/export/docx"),
    ("GET", "/projects/{project_id}/export/pptx"),
    ("GET", "/projects/{project_id}/export/zip"),
    ("GET", "/projects/{project_id}/export/{fmt}"),
    ("GET", "/projects/{project_id}/kit"),
    ("GET", "/projects/{project_id}/lectures"),
    ("GET", "/projects/{project_id}/metrics"),
    ("GET", "/projects/{project_id}/report"),
    ("PATCH", "/projects/{project_id}/kit/item"),
    ("PATCH", "/projects/{project_id}/skeleton"),
    ("POST", "/auth/login"),
    ("POST", "/auth/logout"),
    ("POST", "/projects"),
    ("POST", "/projects/{project_id}/answers"),
    ("POST", "/projects/{project_id}/approve"),
    ("POST", "/projects/{project_id}/assessment"),
    ("POST", "/projects/{project_id}/finish-check"),
    ("POST", "/projects/{project_id}/lectures"),
    ("POST", "/projects/{project_id}/regenerate"),
    ("POST", "/projects/{project_id}/retry"),
    ("POST", "/projects/{project_id}/revert"),
    ("POST", "/projects/{project_id}/skeleton/reset"),
    ("POST", "/run"),
    ("PUT", "/projects/{project_id}/sources/{source_id}/decision"),
]


def api_paths(tmp_path):
    """Пути и методы по схеме OpenAPI: в ней и маршруты подключённых роутеров, в порядке подключения."""
    app = create_app(tmp_path, lambda usage: None, static_dir=tmp_path / "none", background=False)
    return app.openapi()["paths"]


def test_route_list_is_unchanged(tmp_path):
    assert sorted((m.upper(), path) for path, ops in api_paths(tmp_path).items() for m in ops) == ROUTES


def test_fixed_export_routes_come_before_format_route(tmp_path):
    paths = list(api_paths(tmp_path))
    fmt = paths.index("/projects/{project_id}/export/{fmt}")
    assert all(paths.index(f"/projects/{{project_id}}/export/{name}") < fmt for name in ("docx", "pptx", "zip"))


def bundle_ctx(tmp_path):
    from app.api.context import AppContext
    from app.storage.projects import ProjectStore
    return AppContext(store=ProjectStore(tmp_path / "projects"), service=None, make_client=None, limiter=None, data_dir=tmp_path)


def status_of(call):
    from fastapi import HTTPException
    try:
        call()
    except HTTPException as e:
        return e.status_code, e.detail
    return None


def test_load_bundle_rejects_bad_id_missing_run_and_missing_skeleton(tmp_path):
    from app.api.bundle import load_bundle
    ctx = bundle_ctx(tmp_path)
    assert status_of(lambda: load_bundle(ctx, "../etc")) == (404, "Проект не найден")
    ctx.store.write("ab12cd34", "project.json", {"id": "ab12cd34"})
    assert status_of(lambda: load_bundle(ctx, "ab12cd34")) == (404, "Проект не найден")
    ctx.store.write("ab12cd34", "run.json", {"skeleton": None, "request": {}})
    assert status_of(lambda: load_bundle(ctx, "ab12cd34")) == (409, "В проекте нет каркаса")
    bundle = load_bundle(ctx, "ab12cd34", need_skeleton=False)
    assert bundle.kit is None and bundle.report() is None and bundle.project == {"id": "ab12cd34"}


def test_bundle_builds_report_once(tmp_path, monkeypatch):
    import app.api.bundle as bundle_mod
    calls = []
    monkeypatch.setattr(bundle_mod, "build_report", lambda *a: calls.append(a) or {"items": []})
    ctx = bundle_ctx(tmp_path)
    ctx.store.write("ab12cd34", "run.json", {"skeleton": {"modules": []}, "request": {}})
    ctx.store.write("ab12cd34", "assessment.json", {"modules": []})
    bundle = bundle_mod.load_bundle(ctx, "ab12cd34")
    assert bundle.report() is bundle.report() and len(calls) == 1
    assert calls[0][1] == {"modules": []}


def test_valid_id():
    from app.storage.projects import ProjectStore
    assert ProjectStore.valid_id("ab12cd34")
    assert not any(ProjectStore.valid_id(x) for x in ("AB12CD34", "ab12cd3", "ab12cd345", "../ab12cd", ""))
