"""Coordination run lifecycle: create, execute in the background, pause, resume, cancel, and views."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import Actor, record_audit
from app.core.clinical_guard import enforce_operational_scope
from app.core.errors import AppError
from app.core.security import Principal
from app.core.telemetry import WORKFLOW_RUNS, current_correlation_id
from app.db.models import Action, Approval, Incident, WorkflowRun
from app.db.repositories import actions_for_run, approvals_for_run, get_incident, get_run, utcnow
from app.domain.schemas import ActionOut, ApprovalOut, CoordinationProposalIn, RunOut, RunStatus
from app.domain.state_machine import ensure_run_transition
from app.workflows.coordination_graph import (
    NodeTimeout,
    RunCancelled,
    RunContext,
    RunPaused,
    run_graph,
)

log = logging.getLogger(__name__)
_tasks: dict[uuid.UUID, asyncio.Task] = {}


def _actor(p: Principal) -> Actor:
    return Actor(subject=p.subject, role=p.role)


async def create_run(session: AsyncSession, principal: Principal, body: CoordinationProposalIn) -> WorkflowRun:
    enforce_operational_scope(body.operator_notes)
    enforce_operational_scope(body.incident_title)
    now = utcnow()
    incident = Incident(id=uuid.uuid4(), tenant_id=principal.tenant_id, title=body.incident_title,
                        status="OPEN", created_by=principal.subject, created_at=now)
    session.add(incident)
    run = WorkflowRun(
        id=uuid.uuid4(), tenant_id=principal.tenant_id, incident_id=incident.id, status=RunStatus.CREATED.value,
        version=1, input=body.model_dump(mode="json"), checkpoint={"completed": [], "outputs": {}, "actions": []},
        control=None, created_by=principal.subject, correlation_id=current_correlation_id() or uuid.uuid4().hex,
        created_at=now, updated_at=now,
    )
    session.add(run)
    await session.flush()
    await record_audit(session, tenant_id=principal.tenant_id, actor=_actor(principal),
                       action="coordination.run.created", resource_type="workflow_run", resource_id=str(run.id),
                       incident_id=str(incident.id), outcome="accepted", details={"scenario": body.scenario})
    return run


def _run_context(run: WorkflowRun) -> RunContext:
    cp = run.checkpoint or {}
    as_of = datetime.fromisoformat(cp["as_of"]) if cp.get("as_of") else utcnow()
    return RunContext(run_id=run.id, tenant_id=run.tenant_id,
                      actor=Actor(subject=run.created_by, role="coordinator"),
                      scenario=run.input.get("scenario", "surge"), transfer=run.input.get("transfer"),
                      as_of=as_of)


async def execute_run(run_id: uuid.UUID, tenant_id: str) -> str:
    """Runs (or resumes) the graph. Returns the resulting run status."""
    from app.db.session import get_sessionmaker

    async with get_sessionmaker()() as session:
        run = await get_run(session, tenant_id, run_id)
        if run is None:
            return "MISSING"
        if run.status in (RunStatus.COMPLETED.value, RunStatus.CANCELLED.value, RunStatus.AWAITING_APPROVAL.value):
            return run.status
        if run.status != RunStatus.RUNNING.value:
            run.status = ensure_run_transition(run.status, RunStatus.RUNNING).value
        if not run.checkpoint or "as_of" not in run.checkpoint:
            run.checkpoint = {**(run.checkpoint or {}), "as_of": utcnow().isoformat()}
        ctx = _run_context(run)
        checkpoint = dict(run.checkpoint)
        await session.commit()

    final_status: str
    try:
        state = await run_graph(ctx, checkpoint)
        final_status = RunStatus.AWAITING_APPROVAL.value if state["actions"] else RunStatus.COMPLETED.value
    except RunPaused:
        final_status = RunStatus.PAUSED.value
    except RunCancelled:
        final_status = RunStatus.CANCELLED.value
    except NodeTimeout as exc:
        log.warning("node timeout", extra={"workflow_id": str(run_id), "agent_name": exc.node, "outcome": "timeout"})
        final_status = RunStatus.TIMED_OUT.value
    except Exception:
        log.exception("run failed", extra={"workflow_id": str(run_id), "outcome": "failed"})
        final_status = RunStatus.FAILED.value

    async with get_sessionmaker()() as session:
        run = await get_run(session, tenant_id, run_id)
        if run is None:
            return "MISSING"
        if final_status == RunStatus.CANCELLED.value:
            await _cancel_open_actions(session, run)
        run.status = ensure_run_transition(run.status, final_status).value
        run.control = None
        run.updated_at = utcnow()
        await session.commit()
    WORKFLOW_RUNS.labels(status=final_status).inc()
    return final_status


async def _cancel_open_actions(session: AsyncSession, run: WorkflowRun) -> None:
    for action in await actions_for_run(session, run.tenant_id, run.id):
        if action.status == "PROPOSED":
            action.status = "CANCELLED"
            action.updated_at = utcnow()
    for approval in await approvals_for_run(session, run.tenant_id, run.id):
        if approval.status == "PENDING":
            approval.status = "EXPIRED"


def schedule_run(run_id: uuid.UUID, tenant_id: str) -> None:
    task = asyncio.create_task(execute_run(run_id, tenant_id))
    _tasks[run_id] = task


async def wait_for_run(run_id: uuid.UUID, timeout: float = 30.0) -> None:
    task = _tasks.get(run_id)
    if task is not None:
        await asyncio.wait_for(asyncio.shield(task), timeout=timeout)


async def request_pause(session: AsyncSession, principal: Principal, run_id: uuid.UUID, reason: str) -> WorkflowRun:
    run = await _owned_run(session, principal, run_id)
    if run.status not in (RunStatus.RUNNING.value, RunStatus.CREATED.value):
        raise AppError(409, "INVALID_STATE", "Conflict", f"Run cannot be paused from {run.status}.")
    run.control = "PAUSE"
    await record_audit(session, tenant_id=principal.tenant_id, actor=_actor(principal), action="coordination.run.pause_requested",
                       resource_type="workflow_run", resource_id=str(run.id), incident_id=str(run.incident_id),
                       outcome="accepted", details={"reason": reason})
    return run


async def request_cancel(session: AsyncSession, principal: Principal, run_id: uuid.UUID, reason: str) -> WorkflowRun:
    run = await _owned_run(session, principal, run_id)
    if run.status in (RunStatus.COMPLETED.value, RunStatus.CANCELLED.value, RunStatus.FAILED.value):
        raise AppError(409, "INVALID_STATE", "Conflict", f"Run is already {run.status}.")
    if run.status == RunStatus.AWAITING_APPROVAL.value or run.status in (RunStatus.PAUSED.value, RunStatus.TIMED_OUT.value):
        await _cancel_open_actions(session, run)
        run.status = ensure_run_transition(run.status, RunStatus.CANCELLED).value
    else:
        run.control = "CANCEL"  # honoured at the next node boundary
    run.updated_at = utcnow()
    await record_audit(session, tenant_id=principal.tenant_id, actor=_actor(principal), action="coordination.run.cancel_requested",
                       resource_type="workflow_run", resource_id=str(run.id), incident_id=str(run.incident_id),
                       outcome="accepted", details={"reason": reason, "status_at_request": run.status})
    return run


async def request_resume(session: AsyncSession, principal: Principal, run_id: uuid.UUID) -> WorkflowRun:
    run = await _owned_run(session, principal, run_id)
    if run.status not in (RunStatus.PAUSED.value, RunStatus.TIMED_OUT.value):
        raise AppError(409, "INVALID_STATE", "Conflict", f"Run cannot be resumed from {run.status}.")
    run.control = None
    run.status = ensure_run_transition(run.status, RunStatus.RUNNING).value
    run.updated_at = utcnow()
    await record_audit(session, tenant_id=principal.tenant_id, actor=_actor(principal), action="coordination.run.resumed",
                       resource_type="workflow_run", resource_id=str(run.id), incident_id=str(run.incident_id),
                       outcome="accepted", details={"completed_nodes": (run.checkpoint or {}).get("completed", [])})
    return run


async def _owned_run(session: AsyncSession, principal: Principal, run_id: uuid.UUID) -> WorkflowRun:
    run = await get_run(session, principal.tenant_id, run_id)
    if run is None:
        raise AppError(404, "NOT_FOUND", "Not found", "Run not found.")
    return run


def _action_out(a: Action) -> ActionOut:
    return ActionOut(id=a.id, run_id=a.run_id, action_type=a.action_type, target=a.target, status=a.status,
                     params=a.params, outcome=a.outcome, created_at=a.created_at, updated_at=a.updated_at)


def approval_out(ap: Approval, action: Action | None = None) -> ApprovalOut:
    return ApprovalOut(
        id=ap.id, action_id=ap.action_id, action_type=action.action_type if action else "",
        target=action.target if action else "", status=ap.status, required_role=ap.required_role,
        requester_id=ap.requester_id, approver_id=ap.approver_id, expires_at=ap.expires_at,
        decided_at=ap.decided_at, decision_reason=ap.decision_reason,
        params=action.params if action else {},
    )


async def run_view(session: AsyncSession, principal: Principal, run_id: uuid.UUID) -> RunOut:
    run = await _owned_run(session, principal, run_id)
    actions = await actions_for_run(session, run.tenant_id, run.id)
    approvals = await approvals_for_run(session, run.tenant_id, run.id)
    by_action = {a.id: a for a in actions}
    cp = run.checkpoint or {}
    return RunOut(
        id=run.id, incident_id=run.incident_id, status=run.status,
        completed_nodes=list(cp.get("completed", [])), outputs=cp.get("outputs", {}),
        actions=[_action_out(a) for a in actions],
        approvals=[approval_out(ap, by_action.get(ap.action_id)) for ap in approvals],
        created_at=run.created_at, updated_at=run.updated_at, correlation_id=run.correlation_id,
    )


async def refresh_run_status(session: AsyncSession, run: WorkflowRun) -> None:
    """AWAITING_APPROVAL becomes COMPLETED once every proposed action reaches a terminal state."""
    if run.status != RunStatus.AWAITING_APPROVAL.value:
        return
    actions = await actions_for_run(session, run.tenant_id, run.id)
    terminal = {"SUCCEEDED", "FAILED", "REJECTED", "EXPIRED", "CANCELLED"}
    if actions and all(a.status in terminal for a in actions):
        run.status = ensure_run_transition(run.status, RunStatus.COMPLETED).value
        run.updated_at = utcnow()


async def get_incident_or_404(session: AsyncSession, principal: Principal, incident_id: uuid.UUID) -> Incident:
    incident = await get_incident(session, principal.tenant_id, incident_id)
    if incident is None:
        raise AppError(404, "NOT_FOUND", "Not found", "Incident not found.")
    return incident


async def list_runs(session: AsyncSession, principal: Principal, limit: int, offset: int) -> tuple[list[WorkflowRun], int]:
    from sqlalchemy import func

    total = (await session.execute(select(func.count()).select_from(WorkflowRun).where(
        WorkflowRun.tenant_id == principal.tenant_id))).scalar_one()
    rows = await session.execute(select(WorkflowRun).where(WorkflowRun.tenant_id == principal.tenant_id)
                                 .order_by(WorkflowRun.created_at.desc()).limit(limit).offset(offset))
    return list(rows.scalars().all()), int(total)


__all__ = [
    "approval_out",
    "create_run",
    "execute_run",
    "get_incident_or_404",
    "list_runs",
    "refresh_run_status",
    "request_cancel",
    "request_pause",
    "request_resume",
    "run_view",
    "schedule_run",
    "wait_for_run",
]
