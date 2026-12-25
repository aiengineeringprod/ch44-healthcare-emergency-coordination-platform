"""Action execution (approval token, idempotent) and reconciliation of unknown outcomes."""

import uuid

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentPrincipal, DbSession, IdempotencyKey, require, write_guard
from app.core.errors import AppError
from app.core.idempotency import run_idempotent
from app.db.repositories import get_action
from app.domain.schemas import ActionOut, ExecuteIn
from app.workflows import actions as action_flow
from app.workflows.service import _action_out

router = APIRouter(prefix="/v1/actions", tags=["actions"])


@router.get("/{action_id}", response_model=ActionOut, summary="Get an action and its state",
            dependencies=[require("operations:read")])
async def get_one(action_id: uuid.UUID, principal: CurrentPrincipal, session: DbSession) -> ActionOut:
    action = await get_action(session, principal.tenant_id, action_id)
    if action is None:
        raise AppError(404, "NOT_FOUND", "Not found", "Action not found.")
    return _action_out(action)


@router.post("/{action_id}/execute", response_model=ActionOut, summary="Execute an approved action (token, idempotent)",
             dependencies=[require("actions:execute"), write_guard("execute")],
             responses={403: {"description": "Token or policy denial"}, 409: {"description": "Not executable"}})
async def execute(action_id: uuid.UUID, principal: CurrentPrincipal, session: DbSession, key: IdempotencyKey,
                  body: ExecuteIn) -> dict:
    async def op() -> dict:
        action = await action_flow.execute(session, principal, action_id, body.approval_token)
        return _action_out(action).model_dump(mode="json")

    return await run_idempotent(session, tenant_id=principal.tenant_id, key=key,
                                scope=f"actions:execute:{action_id}", body={"action_id": str(action_id)},
                                operation=op)


@router.post("/{action_id}/reconcile", response_model=ActionOut,
             summary="Resolve an UNKNOWN_OUTCOME action by checking the external system",
             dependencies=[require("actions:execute")])
async def reconcile(action_id: uuid.UUID, principal: CurrentPrincipal, session: DbSession) -> ActionOut:
    action = await action_flow.reconcile(session, principal, action_id)
    return _action_out(action)


__all__ = ["router", "select"]
