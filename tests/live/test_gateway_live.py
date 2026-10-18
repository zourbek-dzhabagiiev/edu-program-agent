import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from app.llm import CloudRuGatewayBackend, EMBEDDINGS, LLMClient, PRO, REASONING, UsageTracker, parse_json
from app.llm.catalog import MODELS

pytestmark = pytest.mark.live

ROOT = Path(__file__).resolve().parents[2]


def test_gateway_lists_catalog_models(live_facts):
    models = CloudRuGatewayBackend().list_models()
    live_facts["models"] = sorted(models)
    assert {PRO, REASONING, EMBEDDINGS} <= set(models)
    assert set(MODELS) <= set(models)


def test_pro_json_mode_call(live_facts):
    usage = UsageTracker()
    client = LLMClient(CloudRuGatewayBackend(), usage)
    res = client.complete(
        [{"role": "user", "content": 'Верни JSON {"ok": true} и больше ничего.'}],
        step="live", model=PRO, max_tokens=50, json_mode=True,
    )
    live_facts["cost_rub"] += res.cost_rub
    assert parse_json(res.text).get("ok") is True
    assert res.prompt_tokens > 0 and res.cost_rub > 0


def test_run_request_01_end_to_end(tmp_path, live_facts):
    requests = json.loads((ROOT / "examples" / "requests.json").read_text(encoding="utf-8"))
    text = next(r["text"] for r in requests if r["id"] == "01")
    client = TestClient(create_app(tmp_path, static_dir=tmp_path / "none"))
    r = client.post("/run", json={"text": text})
    assert r.status_code == 200, r.text
    body = r.json()
    live_facts["cost_rub"] += body["usage"]["cost_rub"]
    assert body["ok"]
    assert body["checks"]["totals"]["sum"] == 16
    assert body["checks"]["coverage"]["covered"] == body["checks"]["coverage"]["total"]
    assert body["usage"]["cost_rub"] < 3
