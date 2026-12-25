"""Hash-chained audit trail. Each event stores the hash of its predecessor per tenant, so any edit,
deletion or reordering is detected by verify_chain(). Details are redacted before hashing."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redaction import redact
from app.core.telemetry import current_correlation_id
from app.db.models import AuditEvent

GENESIS = "0" * 64


def _canonical(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def compute_hash(prev_hash: str, body: dict[str, Any]) -> str:
    return hashlib.sha256((prev_hash + _canonical(body)).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Actor:
    subject: str
    role: str


async def record_audit(
    session: AsyncSession,
    *,
    tenant_id: str,
    actor: Actor,
    action: str,
    resource_type: str,
    resource_id: str,
    outcome: str,
    incident_id: str | None = None,
    decision: str | None = None,
    approval_id: str | None = None,
    details: dict[str, Any] | None = None,
    trace_id: str | None = None,
) -> AuditEvent:
    # Serialise chain appends per tenant. Without this, concurrent writers read the same chain head (or none, for a
    # new tenant) and collide on UNIQUE (tenant_id, seq). The transaction-scoped advisory lock is released at commit.
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"audit:{tenant_id}"})
    last = await session.execute(
        select(AuditEvent.seq, AuditEvent.hash)
        .where(AuditEvent.tenant_id == tenant_id)
        .order_by(AuditEvent.seq.desc())
        .limit(1)
        .with_for_update()
    )
    row = last.first()
    seq = (row.seq + 1) if row else 1
    prev = row.hash if row else GENESIS
    now = datetime.now(UTC)
    body = {
        "tenant_id": tenant_id,
        "seq": seq,
        "actor_id": actor.subject,
        "actor_role": actor.role,
        "action": action,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "incident_id": incident_id,
        "decision": decision,
        "approval_id": approval_id,
        "outcome": outcome,
        "details": redact(details or {}),
        "created_at": now.isoformat(),
    }
    event = AuditEvent(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        seq=seq,
        actor_id=actor.subject,
        actor_role=actor.role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        incident_id=incident_id,
        decision=decision,
        approval_id=approval_id,
        outcome=outcome,
        details=body["details"],
        trace_id=trace_id or uuid.uuid4().hex,
        correlation_id=current_correlation_id() or uuid.uuid4().hex,
        created_at=now,
        prev_hash=prev,
        hash=compute_hash(prev, body),
    )
    session.add(event)
    await session.flush()
    return event


def event_body(event: AuditEvent) -> dict[str, Any]:
    created = event.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    return {
        "tenant_id": event.tenant_id,
        "seq": event.seq,
        "actor_id": event.actor_id,
        "actor_role": event.actor_role,
        "action": event.action,
        "resource_type": event.resource_type,
        "resource_id": event.resource_id,
        "incident_id": event.incident_id,
        "decision": event.decision,
        "approval_id": event.approval_id,
        "outcome": event.outcome,
        "details": event.details,
        "created_at": created.isoformat(),
    }


def verify_chain(events: list[AuditEvent]) -> bool:
    """Events must be supplied in seq order for a single tenant."""
    prev = GENESIS
    for event in sorted(events, key=lambda e: e.seq):
        if event.prev_hash != prev:
            return False
        if compute_hash(prev, event_body(event)) != event.hash:
            return False
        prev = event.hash
    return True


async def count_events(session: AsyncSession, tenant_id: str) -> int:
    result = await session.execute(select(func.count()).select_from(AuditEvent).where(AuditEvent.tenant_id == tenant_id))
    return int(result.scalar_one())
