import json

import pytest
from fastapi.testclient import TestClient

from source.txt2sql.api import create_app
from source.txt2sql.llm import LLMError

H = {"X-API-Key": "test-key"}
GOOD = ["```sql\nSELECT COUNT(*) AS n FROM customers\n```", "You have 60 customers."]


@pytest.fixture
def client_for(make_services):
    def _make(replies=(), **overrides):
        svc = make_services(replies, **overrides)
        return TestClient(create_app(svc)), svc
    return _make


def test_health_ready_metrics(client_for):
    c, _ = client_for()
    assert c.get("/health").json()["status"] == "ok"
    assert c.get("/ready").json() == {"status": "ready", "index": True, "database": True}
    assert "t2sql_http_requests_total" in c.get("/metrics").text


def test_auth_required(client_for):
    c, _ = client_for()
    assert c.get("/v1/schema").status_code == 401
    assert c.get("/v1/schema", headers={"X-API-Key": "wrong"}).status_code == 401
    assert c.post("/v1/query", json={"question": "how many customers"}).status_code == 401
    assert c.get("/v1/schema", headers=H).status_code == 200


def test_schema_hides_samples_and_ddl(client_for):
    c, _ = client_for()
    tables = c.get("/v1/schema", headers=H).json()["tables"]
    assert {t["table"] for t in tables} == {"customers", "products", "orders", "order_items"}
    assert set(tables[0]) == {"table", "columns", "references", "row_count"}


def test_query_success_cache_and_audit(client_for, settings):
    c, svc = client_for(GOOD)
    r = c.post("/v1/query", json={"question": "How many customers?"}, headers={**H, "X-Request-ID": "abc123"})
    body = r.json()
    assert r.status_code == 200 and body["success"] and body["rows"] == [[60]] and not body["cached"]
    assert body["answer"] == "You have 60 customers." and r.headers["X-Request-ID"] == "abc123"
    # same question (different spacing/case) -> served from cache, no LLM call (script is exhausted)
    r2 = c.post("/v1/query", json={"question": "  how many   customers? "}, headers=H)
    assert r2.json()["cached"] is True and r2.json()["rows"] == [[60]]
    lines = [json.loads(line) for line in open(settings.audit_log_path)]
    assert len(lines) == 2 and lines[0]["request_id"] == "abc123" and lines[1]["cached"] is True
    assert all(line["caller"].startswith("key:") and "test-key" not in json.dumps(line) for line in lines)


def test_failed_query_is_reported_not_cached(client_for):
    c, _ = client_for(["SELECT nope FROM x"] * 3)
    body = c.post("/v1/query", json={"question": "something odd"}, headers=H).json()
    assert body["success"] is False and body["error"] and len(body["attempts"]) == 3


def test_validation(client_for):
    c, _ = client_for()
    assert c.post("/v1/query", json={"question": "hi"}, headers=H).status_code == 422
    assert c.post("/v1/query", json={}, headers=H).status_code == 422
    long_q = "a" * 600
    assert c.post("/v1/query", json={"question": long_q}, headers=H).status_code == 422


def test_llm_outage_returns_502(client_for):
    c, _ = client_for([LLMError("boom")])
    r = c.post("/v1/query", json={"question": "how many customers"}, headers=H)
    assert r.status_code == 502 and "boom" not in r.text  # internal detail not leaked


def test_rate_limit(client_for):
    c, _ = client_for(rate_limit_per_min=2)
    assert [c.get("/v1/schema", headers=H).status_code for _ in range(3)] == [200, 200, 429]
    assert int(c.get("/v1/schema", headers=H).headers["Retry-After"]) >= 1


def test_auth_disabled_in_dev_when_no_keys(client_for):
    c, _ = client_for(api_keys="")
    assert c.get("/v1/schema").status_code == 200
