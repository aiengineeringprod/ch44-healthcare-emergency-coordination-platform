"""End-to-end scenarios: the primary surge workflow with board recovery, plus three failure paths
(rejection, expiry and cancellation). All run through the HTTP API against the real database."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth_headers
from integration.helpers import decide, execute, find_action, find_approval, start_run, wait_status
from sqlalchemy import update

from app.db.models import Approval
from app.db.session import get_sessionmaker

pytestmark = [pytest.mark.integration]


async def _bed_counts(client):
    board = (await client.get("/v1/operations/board", headers=auth_headers("ed_coordinator"))).json()
    return board["bed_status_counts"].get("AVAILABLE", 0), board["bed_status_counts"].get("OCCUPIED", 0)


async def test_surge_primary_path_recovers_board(client):
    before_available, before_occupied = await _bed_counts(client)
    run_id = await start_run(client, title="Surge primary path")
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL", "FAILED"})
    mon = find_action(run, "allocate_bed", "MONU-101")
    tok = (await decide(client, find_approval(run, mon["id"])["id"], role="bed_manager")).json()["approval_token"]
    ok = await execute(client, mon["id"], tok)
    assert ok.status_code == 200 and ok.json()["status"] == "SUCCEEDED"
    after_available, after_occupied = await _bed_counts(client)
    assert after_available == before_available - 1 and after_occupied == before_occupied + 1


async def test_failure_path_rejection_closes_run_when_all_actions_resolved(client):
    run_id = await start_run(client, title="Rejection path")
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL", "FAILED"})
    for action in run["actions"]:
        ap = find_approval(run, action["id"])
        role = ap["required_role"] if ap["required_role"] != "bed_manager" else "bed_manager"
        r = await decide(client, ap["id"], decision="reject", role=role)
        assert r.status_code == 200, r.text
    final = (await client.get(f"/v1/coordination/runs/{run_id}", headers=auth_headers("ed_coordinator"))).json()
    assert final["status"] == "COMPLETED"
    assert all(a["status"] == "REJECTED" for a in final["actions"])


async def test_failure_path_expired_approval_cannot_execute(client):
    run_id = await start_run(client, title="Expiry path")
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL", "FAILED"})
    mon = find_action(run, "allocate_bed", "MONU-101")
    ap_id = find_approval(run, mon["id"])["id"]
    import uuid

    async with get_sessionmaker()() as s:
        await s.execute(update(Approval).where(Approval.id == uuid.UUID(ap_id))
                        .values(expires_at=datetime.now(UTC) - timedelta(minutes=2)))
        await s.commit()
    r = await decide(client, ap_id, role="bed_manager")
    assert r.status_code == 409 and r.json()["code"] == "APPROVAL_EXPIRED"
    after = (await client.get(f"/v1/actions/{mon['id']}", headers=auth_headers("ed_coordinator"))).json()
    assert after["status"] == "EXPIRED"


async def test_failure_path_cancellation_during_approval_closes_all_proposals(client):
    run_id = await start_run(client, title="Cancellation path")
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL", "FAILED"})
    r = await client.post(f"/v1/coordination/runs/{run_id}/cancel", json={"reason": "surge stood down"},
                          headers=auth_headers("ed_coordinator"))
    assert r.json()["status"] == "CANCELLED"
    mon = find_action(run, "allocate_bed", "MONU-101")
    tok_resp = await decide(client, find_approval(run, mon["id"])["id"], role="bed_manager")
    assert tok_resp.status_code == 409
