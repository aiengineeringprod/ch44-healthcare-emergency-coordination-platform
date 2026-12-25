"""Pause, resume, cancel and timeout behaviour of the LangGraph orchestrator (real database)."""


import uuid

import pytest
from conftest import auth_headers
from integration.helpers import start_run, wait_status
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import DEMO_TENANT, decode_token
from app.db.models import WorkflowRun
from app.db.session import get_sessionmaker
from app.domain.schemas import CoordinationProposalIn, RunStatus
from app.workflows import service

pytestmark = pytest.mark.integration


async def _principal(role="ed_coordinator"):
    return decode_token(get_settings(), auth_headers(role)["Authorization"].split(" ", 1)[1])


async def test_pause_before_start_stops_at_first_node_and_resume_completes(client):
    principal = await _principal()
    async with get_sessionmaker()() as s:
        run = await service.create_run(s, principal, CoordinationProposalIn(incident_title="Pause drill run"))
        run.control = "PAUSE"
        await s.commit()
        run_id = run.id
    status = await service.execute_run(run_id, DEMO_TENANT)
    assert status == RunStatus.PAUSED.value
    async with get_sessionmaker()() as s:
        row = (await s.execute(select(WorkflowRun).where(WorkflowRun.id == run_id))).scalar_one()
        assert row.checkpoint["completed"] == []
    r = await client.post(f"/v1/coordination/runs/{run_id}/resume", headers=auth_headers("ed_coordinator"))
    assert r.status_code == 202
    done = await wait_status(client, str(run_id), {"AWAITING_APPROVAL", "COMPLETED", "FAILED"})
    assert done["status"] == "AWAITING_APPROVAL" and len(done["completed_nodes"]) == 7


async def test_resume_from_checkpoint_skips_completed_nodes(client):
    principal = await _principal()
    async with get_sessionmaker()() as s:
        run = await service.create_run(s, principal, CoordinationProposalIn(incident_title="Checkpoint drill run"))
        await s.commit()
        run_id = run.id
    await service.execute_run(run_id, DEMO_TENANT)  # full run, then simulate a pause mid-way
    async with get_sessionmaker()() as s:
        row = (await s.execute(select(WorkflowRun).where(WorkflowRun.id == run_id))).scalar_one()
        cp = dict(row.checkpoint)
        cp["completed"] = cp["completed"][:2]
        row.checkpoint = cp
        row.status = RunStatus.PAUSED.value
        await s.commit()
    before = dict((await client.get(f"/v1/coordination/runs/{run_id}", headers=auth_headers("ed_coordinator"))).json()["outputs"])
    r = await client.post(f"/v1/coordination/runs/{run_id}/resume", headers=auth_headers("ed_coordinator"))
    assert r.status_code == 202
    done = await wait_status(client, str(run_id), {"AWAITING_APPROVAL", "COMPLETED", "FAILED"})
    assert done["status"] == "AWAITING_APPROVAL"
    assert done["outputs"]["situation_awareness"] == before["situation_awareness"]  # not recomputed


async def test_cancel_closes_open_proposals(client):
    run_id = await start_run(client)
    await wait_status(client, run_id, {"AWAITING_APPROVAL", "FAILED"})
    r = await client.post(f"/v1/coordination/runs/{run_id}/cancel", json={"reason": "incident stood down"},
                          headers=auth_headers("ed_coordinator"))
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    run = (await client.get(f"/v1/coordination/runs/{run_id}", headers=auth_headers("ed_coordinator"))).json()
    assert all(a["status"] == "CANCELLED" for a in run["actions"])


async def test_node_timeout_moves_run_to_timed_out_and_is_resumable(client, monkeypatch):
    from app.core import config as cfg

    principal = await _principal()
    async with get_sessionmaker()() as s:
        run = await service.create_run(s, principal, CoordinationProposalIn(incident_title="Timeout drill run"))
        await s.commit()
        run_id = run.id
    settings = cfg.get_settings()
    monkeypatch.setattr(settings, "graph_node_timeout_seconds", 0.0001)
    status = await service.execute_run(run_id, DEMO_TENANT)
    assert status == RunStatus.TIMED_OUT.value
    monkeypatch.setattr(settings, "graph_node_timeout_seconds", 10.0)
    r = await client.post(f"/v1/coordination/runs/{run_id}/resume", headers=auth_headers("ed_coordinator"))
    assert r.status_code == 202
    done = await wait_status(client, str(run_id), {"AWAITING_APPROVAL", "FAILED"})
    assert done["status"] == "AWAITING_APPROVAL"


async def test_invalid_control_transition_is_409(client):
    run_id = await start_run(client)
    await wait_status(client, run_id, {"AWAITING_APPROVAL", "FAILED"})
    r = await client.post(f"/v1/coordination/runs/{run_id}/resume", headers=auth_headers("ed_coordinator"))
    assert r.status_code == 409 and r.json()["code"] == "INVALID_STATE"
    assert (await client.get(f"/v1/coordination/runs/{uuid.uuid4()}", headers=auth_headers("ed_coordinator"))).status_code == 404

