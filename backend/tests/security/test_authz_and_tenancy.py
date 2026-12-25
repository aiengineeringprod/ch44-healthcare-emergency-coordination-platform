"""Authorization, tenant isolation, approval bypass, replay and binding controls (real database)."""

import uuid
from datetime import UTC

import pytest
from conftest import OTHER_TENANT, auth_headers
from integration.helpers import decide, execute, find_action, find_approval, start_run, wait_status

pytestmark = [pytest.mark.security, pytest.mark.integration]


async def test_unauthenticated_and_malformed_tokens_get_401(client):
    assert (await client.get("/v1/operations/situation")).status_code == 401
    bad = await client.get("/v1/operations/situation", headers={"Authorization": "Bearer not-a-jwt"})
    assert bad.status_code == 401 and bad.json()["code"] == "INVALID_TOKEN"


async def test_missing_scope_is_403(client):
    r = await client.get("/v1/audit/export", headers=auth_headers("ed_coordinator"))
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN"


async def test_cross_tenant_access_is_404_not_403(client):
    run_id = await start_run(client)
    await wait_status(client, run_id, {"AWAITING_APPROVAL", "FAILED"})
    other = auth_headers("ed_coordinator", tenant=OTHER_TENANT)
    assert (await client.get(f"/v1/coordination/runs/{run_id}", headers=other)).status_code == 404
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL"})
    ap = run["approvals"][0]
    r = await client.post("/v1/approvals", json={"approval_id": ap["id"], "decision": "approve", "reason": "cross tenant"},
                          headers=auth_headers("bed_manager", tenant=OTHER_TENANT))
    assert r.status_code == 404
    assert (await client.get(f"/v1/actions/{ap['action_id']}", headers=other)).status_code == 404


async def test_tenant_b_board_excludes_tenant_a_beds(client):
    board = (await client.get("/v1/operations/board", headers=auth_headers("ed_coordinator", tenant=OTHER_TENANT))).json()
    codes = {b["code"] for b in board["beds"]}
    assert "ED-B-01" in codes and "MEDW-201" not in codes


async def test_wrong_role_cannot_approve_and_denial_is_audited(client):
    run_id = await start_run(client)
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL"})
    reassign = find_action(run, "reassign_staff")
    r = await decide(client, find_approval(run, reassign["id"])["id"], role="bed_manager")
    assert r.status_code == 403 and r.json()["code"] == "POLICY_DENIED"
    tl = (await client.get(f"/v1/incidents/{run['incident_id']}/timeline", headers=auth_headers("incident_commander"))).json()
    assert any(e["action"] == "approval.denied" for e in tl["events"])


async def test_requester_cannot_self_approve(client):
    run_id = await start_run(client, role="incident_commander")
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL"}, role="incident_commander")
    reassign = find_action(run, "reassign_staff")
    r = await decide(client, find_approval(run, reassign["id"])["id"], role="incident_commander")
    assert r.status_code == 403 and "separation of duties" in r.json()["detail"]


async def test_token_is_single_use_and_bound_to_requester(client):
    run_id = await start_run(client)
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL"})
    reassign = find_action(run, "reassign_staff")
    tok = (await decide(client, find_approval(run, reassign["id"])["id"], role="incident_commander")).json()["approval_token"]
    other_user = await client.post(f"/v1/actions/{reassign['id']}/execute", json={"approval_token": tok},
                                   headers={**auth_headers("ed_coordinator", subject="user-someone-else"),
                                            "Idempotency-Key": f"k-{uuid.uuid4()}"})
    assert other_user.status_code == 403
    first = await execute(client, reassign["id"], tok)
    assert first.status_code == 200 and first.json()["status"] == "SUCCEEDED"
    replay = await execute(client, reassign["id"], tok, key=f"replay-{uuid.uuid4()}")
    assert replay.status_code == 409 and replay.json()["code"] == "APPROVAL_NOT_USABLE"


async def test_wrong_token_is_rejected(client):
    run_id = await start_run(client)
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL"})
    reassign = find_action(run, "reassign_staff")
    await decide(client, find_approval(run, reassign["id"])["id"], role="incident_commander")
    r = await execute(client, reassign["id"], "forged-token-value-that-is-long-enough")
    assert r.status_code == 403 and r.json()["code"] == "APPROVAL_TOKEN_INVALID"


async def test_expired_approval_cannot_be_approved(client):
    from datetime import datetime, timedelta

    from sqlalchemy import update

    from app.db.models import Approval
    from app.db.session import get_sessionmaker

    run_id = await start_run(client)
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL"})
    reassign = find_action(run, "reassign_staff")
    ap_id = find_approval(run, reassign["id"])["id"]
    async with get_sessionmaker()() as s:
        await s.execute(update(Approval).where(Approval.id == uuid.UUID(ap_id))
                        .values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
        await s.commit()
    r = await decide(client, ap_id, role="incident_commander")
    assert r.status_code == 409 and r.json()["code"] == "APPROVAL_EXPIRED"


async def test_binding_mismatch_blocks_execution(client):
    from sqlalchemy import update

    from app.db.models import Action
    from app.db.session import get_sessionmaker

    run_id = await start_run(client)
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL"})
    reassign = find_action(run, "reassign_staff")
    tok = (await decide(client, find_approval(run, reassign["id"])["id"], role="incident_commander")).json()["approval_token"]
    async with get_sessionmaker()() as s:
        await s.execute(update(Action).where(Action.id == uuid.UUID(reassign["id"])).values(params={
            "role": "RN", "from_department": "ED", "to_department": "ED", "count": 9, "_key": "tampered", "_depends_on": []}))
        await s.commit()
    r = await execute(client, reassign["id"], tok)
    assert r.status_code == 409 and r.json()["code"] == "APPROVAL_BINDING_MISMATCH"


async def test_mutation_without_idempotency_key_is_rejected(client):
    run_id = await start_run(client)
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL"})
    reassign = find_action(run, "reassign_staff")
    tok = (await decide(client, find_approval(run, reassign["id"])["id"], role="incident_commander")).json()["approval_token"]
    r = await client.post(f"/v1/actions/{reassign['id']}/execute", json={"approval_token": tok},
                          headers=auth_headers("ed_coordinator"))
    assert r.status_code == 400 and r.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"
