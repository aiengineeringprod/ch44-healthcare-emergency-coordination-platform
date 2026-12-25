"""Helpers for driving the primary workflow through the API."""

import asyncio
import uuid

from conftest import auth_headers


async def start_run(client, *, role="ed_coordinator", transfer=None, title="Surge coordination run"):
    body = {"incident_title": title, "scenario": "surge"}
    if transfer is not None:
        body["transfer"] = transfer
    r = await client.post("/v1/coordination/proposals", json=body, headers=auth_headers(role))
    assert r.status_code == 202, r.text
    return r.json()["run_id"]


async def wait_status(client, run_id, wanted: set[str], role="ed_coordinator", timeout=20.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while True:
        r = await client.get(f"/v1/coordination/runs/{run_id}", headers=auth_headers(role))
        assert r.status_code == 200, r.text
        data = r.json()
        if data["status"] in wanted or loop.time() > end:
            return data
        await asyncio.sleep(0.1)


async def decide(client, approval_id, decision="approve", role="bed_manager"):
    return await client.post("/v1/approvals", json={"approval_id": approval_id, "decision": decision,
                                                    "reason": "Reviewed synthetic operational data"},
                             headers=auth_headers(role))


async def execute(client, action_id, token, role="ed_coordinator", key=None):
    h = auth_headers(role)
    h["Idempotency-Key"] = key or f"exec-{uuid.uuid4()}"
    return await client.post(f"/v1/actions/{action_id}/execute", json={"approval_token": token}, headers=h)


def find_action(run, action_type, target=None):
    for a in run["actions"]:
        if a["action_type"] == action_type and (target is None or a["target"] == target):
            return a
    raise AssertionError(f"no {action_type} action {target}")


def find_approval(run, action_id):
    for ap in run["approvals"]:
        if ap["action_id"] == action_id:
            return ap
    raise AssertionError("approval missing")
