"""Approval decisions. Approval is bound to one action, one requester, one parameter hash and an expiry.
The approver must hold the required role (or the incident-commander override for resource actions) and
must not be the requester (separation of duties). Approving returns a single-use token, shown once."""

from __future__ import annotations

import hashlib
import secrets
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import Actor, record_audit
from app.core.errors import AppError
from app.core.policy import get_policy_engine
from app.core.security import Principal
from app.core.telemetry import APPROVALS, POLICY_DENIALS
from app.db.models import Action, Approval
from app.db.repositories import get_action, get_approval, get_run, utcnow
from app.domain.schemas import ApprovalDecisionIn
from app.domain.state_machine import ensure_action_transition
from app.workflows.service import approval_out, refresh_run_status


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def decide(session: AsyncSession, principal: Principal, body: ApprovalDecisionIn) -> tuple[Approval, Action, str | None]:
    approval = await get_approval(session, principal.tenant_id, body.approval_id)
    if approval is None:
        raise AppError(404, "NOT_FOUND", "Not found", "Approval not found.")
    action = await get_action(session, principal.tenant_id, approval.action_id)
    if action is None:
        raise AppError(404, "NOT_FOUND", "Not found", "Action not found.")
    actor = Actor(subject=principal.subject, role=principal.role)
    now = utcnow()
    run_row = await get_run(session, principal.tenant_id, action.run_id) if action.run_id else None
    incident = str(run_row.incident_id) if run_row else None

    if approval.status != "PENDING":
        raise AppError(409, "APPROVAL_NOT_PENDING", "Conflict", f"Approval is {approval.status}.")
    if approval.expires_at <= now:
        approval.status = "EXPIRED"
        action.status = ensure_action_transition(action.status, "EXPIRED").value
        await session.commit()
        raise AppError(409, "APPROVAL_EXPIRED", "Conflict", "The approval window has expired.")

    decision = get_policy_engine().can_decide_approval(principal, action.action_type, approval.requester_id)
    if not decision.allowed:
        POLICY_DENIALS.labels(action=action.action_type).inc()
        await record_audit(session, tenant_id=principal.tenant_id, actor=actor, action="approval.denied",
                           resource_type="approval", resource_id=str(approval.id), decision="deny",
                           approval_id=str(approval.id), outcome="denied", incident_id=incident,
                           details={"reason": decision.reason, "policy_version": decision.policy_version,
                                    "action_type": action.action_type})
        await session.commit()
        raise AppError(403, "POLICY_DENIED", "Forbidden", decision.reason)

    token: str | None = None
    approval.approver_id = principal.subject
    approval.decided_at = now
    approval.decision_reason = body.reason
    if body.decision == "approve":
        token = secrets.token_urlsafe(32)
        approval.status = "APPROVED"
        approval.token_hash = token_hash(token)
        action.status = ensure_action_transition(action.status, "APPROVED").value
    else:
        approval.status = "REJECTED"
        action.status = ensure_action_transition(action.status, "REJECTED").value
    action.updated_at = now
    APPROVALS.labels(decision=body.decision).inc()
    await record_audit(session, tenant_id=principal.tenant_id, actor=actor,
                       action=f"approval.{body.decision}d", resource_type="action", resource_id=str(action.id),
                       decision="allow", approval_id=str(approval.id), outcome=approval.status.lower(),
                       incident_id=incident, details={"action_type": action.action_type, "target": action.target,
                                                  "params_hash": action.params_hash, "reason": body.reason})
    run = await get_run(session, principal.tenant_id, action.run_id) if action.run_id else None
    if run is not None:
        await refresh_run_status(session, run)
    await session.commit()
    return approval, action, token


__all__ = ["approval_out", "decide", "token_hash", "uuid"]
