"""Approval queue and decisions. The approval token is returned once, to the approver."""

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import CurrentPrincipal, DbSession, PagingDep, require, write_guard
from app.core.config import get_settings
from app.db.models import Action, Approval
from app.domain.schemas import ApprovalDecisionIn, ApprovalDecisionOut, Page
from app.workflows import approvals as approval_flow
from app.workflows.service import approval_out

router = APIRouter(prefix="/v1/approvals", tags=["approvals"])


@router.get("", summary="List approvals (paginated, optional status filter)", dependencies=[require("approvals:read")])
async def list_approvals(principal: CurrentPrincipal, session: DbSession, paging: PagingDep,
                         status: str | None = None) -> dict:
    base = select(Approval, Action).join(Action, Action.id == Approval.action_id).where(
        Approval.tenant_id == principal.tenant_id)
    if status:
        base = base.where(Approval.status == status)
    total = (await session.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    rows = (await session.execute(base.order_by(Approval.expires_at).limit(paging.limit).offset(paging.offset))).all()
    return {"page": Page(limit=paging.limit, offset=paging.offset, total=int(total)).model_dump(),
            "items": [approval_out(ap, act).model_dump(mode="json") for ap, act in rows]}


@router.post("", response_model=ApprovalDecisionOut, summary="Approve or reject a proposed action",
             dependencies=[require("approvals:decide"), write_guard("approvals")],
             responses={403: {"description": "Policy denied"}, 409: {"description": "Not pending or expired"}})
async def decide(body: ApprovalDecisionIn, principal: CurrentPrincipal, session: DbSession) -> ApprovalDecisionOut:
    approval, action, token = await approval_flow.decide(session, principal, body)
    view = approval_out(approval, action)
    return ApprovalDecisionOut(approval=view, approval_token=token)


__all__ = ["get_settings", "router"]
