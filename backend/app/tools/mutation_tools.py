"""Mutation tools. They are reachable only through an approved action (see workflows/actions.py),
and they call the sandbox adapter under a timeout. Parameters are validated against the registry model."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from app.adapters import sandbox_hospital
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.telemetry import TOOL_FAILURES
from app.tools.registry import get_tool

MUTATION_TOOL_FOR_ACTION = {
    "allocate_bed": "allocate_bed",
    "reassign_staff": "reassign_staff",
    "submit_transfer": "submit_transfer",
}


class UnknownOutcome(Exception):
    """The external call did not return in time; the outcome must be reconciled, never blindly retried."""


async def invoke_mutation(*, tenant_id: str, action_id: uuid.UUID, action_type: str, params: dict[str, Any]) -> dict:
    tool_name = MUTATION_TOOL_FOR_ACTION.get(action_type)
    if tool_name is None:
        raise AppError(403, "TOOL_NOT_ALLOWLISTED", "Forbidden", f"No mutation tool for '{action_type}'.")
    spec = get_tool(tool_name)
    clean = spec.input_model.model_validate({k: v for k, v in params.items() if not k.startswith("_")})
    try:
        return await asyncio.wait_for(
            sandbox_hospital.apply(tenant_id=tenant_id, action_id=action_id, action_type=action_type,
                                   params=clean.model_dump()),
            timeout=get_settings().action_timeout_seconds,
        )
    except TimeoutError as exc:
        raise UnknownOutcome(str(exc)) from exc
    except Exception:
        TOOL_FAILURES.labels(tool=tool_name).inc()
        raise
