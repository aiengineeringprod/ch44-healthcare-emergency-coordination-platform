"""Break-glass access: justification required, time-boxed, and always audited. It grants read-only
encounter visibility and no approval or write rights."""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter

from app.api.deps import CurrentPrincipal, DbSession, require
from app.core.audit import Actor, record_audit
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.models import BreakGlassGrant
from app.domain.schemas import BreakGlassIn

router = APIRouter(prefix="/v1/access", tags=["access"])


@router.post("/break-glass", status_code=201, summary="Request time-boxed break-glass encounter access",
             dependencies=[require("incidents:read")])
async def break_glass(body: BreakGlassIn, principal: CurrentPrincipal, session: DbSession) -> dict:
    settings = get_settings()
    if body.minutes > settings.break_glass_max_minutes:
        raise AppError(422, "BREAK_GLASS_DURATION", "Validation failed", "Duration exceeds the policy maximum.")
    now = datetime.now(UTC)
    grant = BreakGlassGrant(id=uuid.uuid4(), tenant_id=principal.tenant_id, subject=principal.subject,
                            reason=body.reason, expires_at=now + timedelta(minutes=body.minutes), created_at=now)
    session.add(grant)
    await session.flush()
    await record_audit(session, tenant_id=principal.tenant_id, actor=Actor(principal.subject, principal.role),
                       action="access.break_glass.granted", resource_type="break_glass_grant",
                       resource_id=str(grant.id), decision="allow", outcome="granted",
                       details={"reason": body.reason, "minutes": body.minutes})
    await session.commit()
    return {"grant_id": str(grant.id), "expires_at": grant.expires_at.isoformat(), "scope": "encounters:read"}
