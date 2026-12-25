"""Failure injection: timeouts with unknown outcome, reconciliation without double writes, duplicate delivery,
and database outage behaviour."""

import uuid

import pytest
from conftest import auth_headers
from integration.helpers import decide, execute, find_action, find_approval, start_run, wait_status
from sqlalchemy import func, select

from app.adapters import sandbox_hospital
from app.core import config as cfg
from app.db.models import SandboxOutbox
from app.db.session import get_sessionmaker

pytestmark = [pytest.mark.failure, pytest.mark.integration]


async def _approved_allocation(client):
    run_id = await start_run(client)
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL"})
    # Use a single proposal with no dependencies: the commander-approved reassignment.
    reassign = find_action(run, "reassign_staff")
    tok = (await decide(client, find_approval(run, reassign["id"])["id"], role="incident_commander")).json()["approval_token"]
    return reassign, tok


async def test_timeout_after_write_yields_unknown_outcome_then_reconciles_without_double_write(client, monkeypatch):
    settings = cfg.get_settings()
    reassign, tok = await _approved_allocation(client)
    monkeypatch.setattr(settings, "sandbox_fault_mode", "timeout_after_write")
    r = await execute(client, reassign["id"], tok)
    assert r.status_code == 200 and r.json()["status"] == "UNKNOWN_OUTCOME"

    # Blind retry is not allowed: the token is consumed and the action is not executable again.
    retry = await execute(client, reassign["id"], tok, key=f"retry-{uuid.uuid4()}")
    assert retry.status_code == 409

    monkeypatch.setattr(settings, "sandbox_fault_mode", "none")
    rec = await client.post(f"/v1/actions/{reassign['id']}/reconcile", headers=auth_headers("ed_coordinator"))
    assert rec.status_code == 200 and rec.json()["status"] == "SUCCEEDED"
    async with get_sessionmaker()() as s:
        n = (await s.execute(select(func.count()).select_from(SandboxOutbox).where(
            SandboxOutbox.idempotency_key == sandbox_hospital.idempotency_key_for(uuid.UUID(reassign["id"]))))).scalar_one()
    assert n == 1, "the external write must happen exactly once"


async def test_timeout_before_write_reconciles_to_failed(client, monkeypatch):
    settings = cfg.get_settings()
    reassign, tok = await _approved_allocation(client)
    monkeypatch.setattr(settings, "sandbox_fault_mode", "timeout_before_write")
    r = await execute(client, reassign["id"], tok)
    assert r.json()["status"] == "UNKNOWN_OUTCOME"
    monkeypatch.setattr(settings, "sandbox_fault_mode", "none")
    rec = await client.post(f"/v1/actions/{reassign['id']}/reconcile", headers=auth_headers("ed_coordinator"))
    assert rec.json()["status"] == "FAILED"


async def test_reconcile_rejects_actions_that_are_not_unknown(client):
    reassign, _ = await _approved_allocation(client)
    rec = await client.post(f"/v1/actions/{reassign['id']}/reconcile", headers=auth_headers("ed_coordinator"))
    assert rec.status_code == 409 and rec.json()["code"] == "NOT_RECONCILABLE"


async def test_duplicate_delivery_with_same_idempotency_key_is_not_applied_twice(client):
    body = {"event_type": "BED_STATUS", "event_time": "2026-12-25T10:00:00Z", "source": "ADT-sandbox", "payload": {}}
    h = {**auth_headers("bed_manager"), "Idempotency-Key": f"dup-{uuid.uuid4()}"}
    first = await client.post("/v1/operations/events", json=body, headers=h)
    second = await client.post("/v1/operations/events", json=body, headers=h)
    assert first.status_code == 202 and first.json() == second.json()
    conflict = await client.post("/v1/operations/events", json={**body, "source": "OTHER"}, headers=h)
    assert conflict.status_code == 409 and conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"


async def test_database_outage_is_reported_as_503(client, monkeypatch):
    from app.api import health

    class Broken:
        def __call__(self):
            raise ConnectionError("simulated outage")

    monkeypatch.setattr(health, "get_sessionmaker", lambda: Broken())
    r = await client.get("/readyz")
    assert r.status_code == 503 and r.json()["code"] == "DEPENDENCY_UNAVAILABLE"
    assert "simulated outage" not in r.text


async def test_unexpected_error_hides_internals(client, monkeypatch):
    from app.api import resources

    def boom(*a, **k):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(resources, "select", boom)
    r = await client.get("/v1/resources/availability", headers=auth_headers("ed_coordinator"))
    assert r.status_code == 500 and "secret internal detail" not in r.text and r.json()["code"] == "INTERNAL_ERROR"
