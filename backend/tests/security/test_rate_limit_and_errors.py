import pytest
from conftest import auth_headers

from app.core import config as cfg
from app.core.ratelimit import reset_rate_limits

pytestmark = [pytest.mark.security, pytest.mark.integration]


async def test_rate_limit_returns_429_problem(client, monkeypatch):
    reset_rate_limits()
    monkeypatch.setattr(cfg.get_settings(), "rate_limit_per_minute", 2)
    statuses = []
    for i in range(3):
        r = await client.post("/v1/operations/events", json={
            "event_type": "BED_STATUS", "event_time": "2026-12-25T10:00:00Z", "payload": {}},
            headers={**auth_headers("bed_manager"), "Idempotency-Key": f"rl-{i}"})
        statuses.append(r.status_code)
    assert statuses[-1] == 429 and statuses[0] == 202
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"] == "RATE_LIMITED" and r.json()["correlation_id"]


async def test_errors_are_problem_json_without_internal_details(client):
    r = await client.get("/v1/coordination/runs/not-a-uuid", headers=auth_headers("ed_coordinator"))
    assert r.status_code == 422 and r.headers["content-type"].startswith("application/problem+json")
    assert "Traceback" not in r.text
