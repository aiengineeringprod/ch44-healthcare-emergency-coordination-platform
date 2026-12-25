"""Minimum-necessary encounter view. Requires encounters:read or an active break-glass grant; every access is audited."""

from fastapi import APIRouter

from app.api.deps import CurrentPrincipal, DbSession, require
from app.core.audit import Actor, record_audit
from app.tools.read_tools import read_encounter

router = APIRouter(prefix="/v1/encounters", tags=["encounters"])


@router.get("/{ref}", summary="Minimum-necessary encounter flow view (break-glass or encounters:read)",
            dependencies=[require("incidents:read")],
            responses={403: {"description": "Break-glass required"}, 404: {"description": "Not found"}})
async def get_encounter_view(ref: str, principal: CurrentPrincipal, session: DbSession) -> dict:
    record = await read_encounter(session, principal, ref)
    await record_audit(session, tenant_id=principal.tenant_id, actor=Actor(principal.subject, principal.role),
                       action="encounter.viewed", resource_type="encounter", resource_id=ref, decision="allow",
                       outcome="viewed", details={"fields": sorted(record.keys())})
    await session.commit()
    return record
