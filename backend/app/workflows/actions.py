"""Action execution and reconciliation.

Execution is allowed only when every gate holds: a valid single-use approval token, the token's approval is
APPROVED and unexpired, the requester is the executor, the parameter hash still matches the approved action,
and dependency actions have SUCCEEDED. A timeout yields UNKNOWN_OUTCOME; it is never retried. Reconciliation
checks the external system by idempotency key and resolves the action to SUCCEEDED or FAILED."""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters import sandbox_hospital
from app.core.audit import Actor, record_audit
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.policy import get_policy_engine
from app.core.security import Principal
from app.core.telemetry import POLICY_DENIALS, UNKNOWN_OUTCOMES
from app.db.models import Action, Approval
from app.db.repositories import approval_for_action, get_action, get_run, params_hash, utcnow
from app.domain.state_machine import ensure_action_transition
from app.tools.mutation_tools import UnknownOutcome, invoke_mutation
from app.workflows.approvals import token_hash
from app.workflows.service import refresh_run_status

log = logging.getLogger(__name__)


async def _dependencies_satisfied(session: AsyncSession, action: Action) -> list[str]:
    deps = list(action.params.get("_depends_on", []))
    if not deps or action.run_id is None:
        return []
    rows = (await session.execute(select(Action).where(
        Action.tenant_id == action.tenant_id, Action.run_id == action.run_id))).scalars().all()
    by_key = {a.params.get("_key"): a for a in rows}
    return [d for d in deps if by_key.get(d) is None or by_key[d].status != "SUCCEEDED"]


async def execute(session: AsyncSession, principal: Principal, action_id: uuid.UUID, approval_token: str) -> Action:
    action = await get_action(session, principal.tenant_id, action_id)
    if action is None:
        raise AppError(404, "NOT_FOUND", "Not found", "Action not found.")
    approval = await approval_for_action(session, principal.tenant_id, action_id)
    actor = Actor(subject=principal.subject, role=principal.role)
    run_row = await get_run(session, principal.tenant_id, action.run_id) if action.run_id else None
    incident = str(run_row.incident_id) if run_row else None
    if approval is None or approval.token_hash != token_hash(approval_token):
        await record_audit(session, tenant_id=principal.tenant_id, actor=actor, action="action.execute.denied",
                           resource_type="action", resource_id=str(action_id), decision="deny", outcome="denied",
                           details={"reason": "approval token does not match the action"})
        await session.commit()
        raise AppError(403, "APPROVAL_TOKEN_INVALID", "Forbidden", "The approval token does not match this action.")

    decision = get_policy_engine().can_execute(principal, approval.requester_id)
    if not decision.allowed:
        POLICY_DENIALS.labels(action=action.action_type).inc()
        await record_audit(session, tenant_id=principal.tenant_id, actor=actor, action="action.execute.denied",
                           resource_type="action", resource_id=str(action_id), decision="deny", outcome="denied",
                           approval_id=str(approval.id), incident_id=incident, details={"reason": decision.reason})
        await session.commit()
        raise AppError(403, "POLICY_DENIED", "Forbidden", decision.reason)

    if approval.status != "APPROVED" or approval.consumed_at is not None:
        raise AppError(409, "APPROVAL_NOT_USABLE", "Conflict", f"Approval is {approval.status}; tokens are single use.")
    if approval.expires_at <= utcnow():
        approval.status = "EXPIRED"
        action.status = ensure_action_transition(action.status, "EXPIRED").value
        await session.commit()
        raise AppError(409, "APPROVAL_EXPIRED", "Conflict", "The approval window has expired.")
    if params_hash(action.action_type, action.target, action.params) != action.params_hash:
        raise AppError(409, "APPROVAL_BINDING_MISMATCH", "Conflict", "The action no longer matches its approval.")
    missing = await _dependencies_satisfied(session, action)
    if missing:
        raise AppError(409, "DEPENDENCY_NOT_SATISFIED", "Conflict",
                       f"Dependencies not yet succeeded: {', '.join(missing)}")

    # Atomic single-use consumption: only one caller can flip APPROVED to CONSUMED.
    claimed = await session.execute(
        update(Approval).where(Approval.id == approval.id, Approval.status == "APPROVED", Approval.consumed_at.is_(None))
        .values(status="CONSUMED", consumed_at=utcnow())
    )
    if claimed.rowcount != 1:
        raise AppError(409, "APPROVAL_REPLAY", "Conflict", "This approval token has already been used.")
    action.status = ensure_action_transition(action.status, "EXECUTING").value
    action.updated_at = utcnow()
    await session.commit()

    try:
        outcome = await invoke_mutation(tenant_id=principal.tenant_id, action_id=action.id,
                                        action_type=action.action_type, params=action.params)
        action.status = ensure_action_transition(action.status, "SUCCEEDED").value
        action.outcome = {"result": "succeeded", **outcome}
        verdict = "succeeded"
    except UnknownOutcome as exc:
        action.status = ensure_action_transition(action.status, "UNKNOWN_OUTCOME").value
        action.outcome = {"result": "unknown_outcome", "reason": "timeout; reconcile before any retry",
                          "error": str(exc)[:200]}
        UNKNOWN_OUTCOMES.labels(action=action.action_type).inc()
        verdict = "unknown_outcome"
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001
        action.status = ensure_action_transition(action.status, "FAILED").value
        action.outcome = {"result": "failed", "error_type": type(exc).__name__}
        verdict = "failed"

    action.updated_at = utcnow()
    await record_audit(session, tenant_id=principal.tenant_id, actor=actor, action="action.executed",
                       resource_type="action", resource_id=str(action.id), decision="allow",
                       approval_id=str(approval.id), outcome=verdict, incident_id=incident,
                       details={"action_type": action.action_type, "target": action.target})
    if run_row is not None:
        await refresh_run_status(session, run_row)
    await session.commit()
    return action


async def reconcile(session: AsyncSession, principal: Principal, action_id: uuid.UUID) -> Action:
    action = await get_action(session, principal.tenant_id, action_id)
    if action is None:
        raise AppError(404, "NOT_FOUND", "Not found", "Action not found.")
    if action.status != "UNKNOWN_OUTCOME":
        raise AppError(409, "NOT_RECONCILABLE", "Conflict", f"Action is {action.status}.")
    run_row = await get_run(session, principal.tenant_id, action.run_id) if action.run_id else None
    incident = str(run_row.incident_id) if run_row else None
    found = await sandbox_hospital.reconcile(tenant_id=principal.tenant_id, action_id=action.id)
    action.status = ensure_action_transition(action.status, "SUCCEEDED" if found else "FAILED").value
    action.outcome = {"result": "reconciled_succeeded" if found else "reconciled_failed",
                      "idempotency_key": sandbox_hospital.idempotency_key_for(action.id)}
    action.updated_at = utcnow()
    await record_audit(session, tenant_id=principal.tenant_id, actor=Actor(principal.subject, principal.role),
                       action="action.reconciled", resource_type="action", resource_id=str(action.id),
                       outcome=action.status.lower(), incident_id=incident,
                       details={"found_in_external_system": found})
    if run_row is not None:
        await refresh_run_status(session, run_row)
    await session.commit()
    return action


__all__ = ["execute", "get_settings", "reconcile"]
