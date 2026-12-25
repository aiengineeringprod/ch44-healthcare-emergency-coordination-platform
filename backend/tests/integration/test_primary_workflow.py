"""Primary workflow: operational event -> snapshot -> forecast -> proposals -> role-based approval ->
sandbox execution -> reconciled board and audit timeline."""

import pytest
from conftest import auth_headers
from integration.helpers import decide, execute, find_action, find_approval, start_run, wait_status

pytestmark = pytest.mark.integration


async def test_situation_board_and_forecast_endpoints(client):
    r = await client.get("/v1/operations/situation", headers=auth_headers("ed_coordinator"))
    assert r.status_code == 200
    snap = r.json()
    assert snap["agent_name"] == "situation_awareness" and snap["schema_version"] == "1.0"
    assert snap["evidence"] and 0 <= snap["confidence"] <= 1
    board = (await client.get("/v1/operations/board", headers=auth_headers("ed_coordinator"))).json()
    assert board["bed_status_counts"]["AVAILABLE"] >= 1
    fc = await client.post("/v1/capacity/forecasts?scenario=surge", headers=auth_headers("ed_coordinator"))
    assert fc.status_code == 200 and fc.json()["scenario"] == "surge"


async def test_proposal_run_produces_gated_actions_with_dependencies(client):
    run_id = await start_run(client)
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL", "COMPLETED", "FAILED"})
    assert run["status"] == "AWAITING_APPROVAL", run
    assert run["completed_nodes"][-1] == "governance_audit"
    assert all(a["status"] == "PROPOSED" for a in run["actions"])
    allocate = find_action(run, "allocate_bed", "MEDW-201")
    assert allocate["params"]["_depends_on"] == ["reassign_staff:ED->MEDW:RN:2"]
    assert "approval_token" not in str(run)


async def test_full_path_approve_execute_reconcile_and_timeline(client):
    run_id = await start_run(client, transfer={
        "encounter_ref": "PT-SYN-0004", "destination_facility_code": "RC-02",
        "receiving_capability_confirmed": True, "transport_booked": True, "records_packet_ready": True})
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL", "FAILED"})
    reassign = find_action(run, "reassign_staff")
    allocate = find_action(run, "allocate_bed", "MEDW-201")
    transfer = find_action(run, "submit_transfer", "PT-SYN-0004")

    # Role-based approval: bed allocation needs bed_manager; the reassignment needs incident_commander.
    wrong = await decide(client, find_approval(run, allocate["id"])["id"], role="ed_coordinator")
    assert wrong.status_code == 403
    alloc_tok = (await decide(client, find_approval(run, allocate["id"])["id"], role="bed_manager")).json()["approval_token"]
    re_tok = (await decide(client, find_approval(run, reassign["id"])["id"], role="incident_commander")).json()["approval_token"]

    # Dependency gate: the allocation is approved but cannot execute before the staff reassignment succeeds.
    gated = await execute(client, allocate["id"], alloc_tok)
    assert gated.status_code == 409 and gated.json()["code"] == "DEPENDENCY_NOT_SATISFIED"

    done = await execute(client, reassign["id"], re_tok)
    assert done.status_code == 200 and done.json()["status"] == "SUCCEEDED", done.text
    ok = await execute(client, allocate["id"], alloc_tok)
    assert ok.status_code == 200 and ok.json()["status"] == "SUCCEEDED", ok.text

    # Clinician approval is mandatory for the transfer; an incident commander cannot approve it.
    ap_tr = find_approval(run, transfer["id"])
    assert (await decide(client, ap_tr["id"], role="incident_commander")).status_code == 403
    tok = (await decide(client, ap_tr["id"], role="clinician_approver")).json()["approval_token"]
    executed = await execute(client, transfer["id"], tok)
    assert executed.status_code == 200 and executed.json()["status"] == "SUCCEEDED"

    final = (await client.get(f"/v1/coordination/runs/{run_id}", headers=auth_headers("ed_coordinator"))).json()
    assert final["status"] == "AWAITING_APPROVAL"  # other proposals remain open

    board = (await client.get("/v1/operations/board", headers=auth_headers("ed_coordinator"))).json()
    assert any(b["code"] == "MEDW-201" and b["status"] == "OCCUPIED" for b in board["beds"])

    tl = await client.get(f"/v1/incidents/{final['incident_id']}/timeline", headers=auth_headers("incident_commander"))
    assert tl.status_code == 200
    body = tl.json()
    assert body["chain_valid"] is True
    actions = [e["action"] for e in body["events"]]
    assert "coordination.run.created" in actions and "action.executed" in actions and "approval.approved" in actions


async def test_rejection_path_closes_action_and_completes_run(client):
    run_id = await start_run(client)
    run = await wait_status(client, run_id, {"AWAITING_APPROVAL", "FAILED"})
    ap = run["approvals"][0]
    r = await decide(client, ap["id"], decision="reject", role=("bed_manager" if ap["required_role"] == "bed_manager"
                                                              else "incident_commander"))
    assert r.status_code == 200 and r.json()["approval_token"] is None
    after = await client.get(f"/v1/actions/{ap['action_id']}", headers=auth_headers("ed_coordinator"))
    assert after.json()["status"] == "REJECTED"


async def test_export_is_json_or_csv_with_chain_flag(client):
    j = await client.get("/v1/audit/export?format=json", headers=auth_headers("governance_auditor"))
    assert j.status_code == 200 and j.json()["chain_valid"] is True and j.json()["count"] > 0
    c = await client.get("/v1/audit/export?format=csv", headers=auth_headers("governance_auditor"))
    assert c.status_code == 200 and c.headers["x-chain-valid"] == "true"
    assert c.text.splitlines()[0].startswith("seq,created_at")


async def test_tools_catalogue_and_openapi_are_served(client):
    tools = await client.get("/v1/tools", headers=auth_headers("ed_coordinator"))
    names = {t["name"] for t in tools.json()["items"]}
    assert {"allocate_bed", "submit_transfer", "read_encounter_minimum_necessary"} <= names
    spec = await client.get("/openapi.json")
    assert spec.status_code == 200 and "/v1/approvals" in spec.json()["paths"]
    assert (await client.get("/docs")).status_code == 200
