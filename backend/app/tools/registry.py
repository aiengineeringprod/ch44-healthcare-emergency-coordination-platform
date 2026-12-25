"""Allowlisted tool registry. A tool that is not registered here cannot be invoked by any agent or graph.
Each tool declares input/output models, required scopes, side-effect class, timeout and idempotency."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel

from app.core.errors import AppError


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    output_fields: tuple[str, ...]
    required_scopes: frozenset[str]
    side_effect: Literal["read", "mutation"]
    timeout_seconds: float
    idempotent: bool
    requires_approval: bool = False
    tags: tuple[str, ...] = field(default_factory=tuple)


class ReadEncounterInput(BaseModel):
    encounter_ref: str
    break_glass_grant_id: str | None = None


class AllocateBedInput(BaseModel):
    encounter_ref: str
    bed_code: str
    department_code: str


class ReassignStaffInput(BaseModel):
    role: str
    from_department: str
    to_department: str
    count: int


class SubmitTransferInput(BaseModel):
    encounter_ref: str
    destination_facility_code: str
    transport_resource: str | None = None


TOOL_REGISTRY: dict[str, ToolSpec] = {
    "read_encounter_minimum_necessary": ToolSpec(
        name="read_encounter_minimum_necessary",
        description="Read an encounter's operational flow status. Requires encounters:read (break-glass).",
        input_model=ReadEncounterInput,
        output_fields=("ref", "department_code", "bed_class", "flow_status", "wait_minutes"),
        required_scopes=frozenset({"encounters:read"}),
        side_effect="read",
        timeout_seconds=2.0,
        idempotent=True,
        tags=("read", "phi-minimum-necessary"),
    ),
    "allocate_bed": ToolSpec(
        name="allocate_bed",
        description="Assign a usable bed to an encounter in the sandbox board. Approval-gated.",
        input_model=AllocateBedInput,
        output_fields=("applied", "idempotency_key"),
        required_scopes=frozenset({"actions:execute"}),
        side_effect="mutation",
        timeout_seconds=2.0,
        idempotent=True,
        requires_approval=True,
    ),
    "reassign_staff": ToolSpec(
        name="reassign_staff",
        description="Move RN capacity between departments in the sandbox roster. Approval-gated.",
        input_model=ReassignStaffInput,
        output_fields=("applied", "idempotency_key"),
        required_scopes=frozenset({"actions:execute"}),
        side_effect="mutation",
        timeout_seconds=2.0,
        idempotent=True,
        requires_approval=True,
    ),
    "submit_transfer": ToolSpec(
        name="submit_transfer",
        description="Submit a transfer request to the sandbox. Clinician approval is mandatory.",
        input_model=SubmitTransferInput,
        output_fields=("applied", "idempotency_key"),
        required_scopes=frozenset({"actions:execute"}),
        side_effect="mutation",
        timeout_seconds=2.0,
        idempotent=True,
        requires_approval=True,
    ),
}


def get_tool(name: str) -> ToolSpec:
    spec = TOOL_REGISTRY.get(name)
    if spec is None:
        raise AppError(403, "TOOL_NOT_ALLOWLISTED", "Forbidden", f"Tool '{name}' is not allowlisted.")
    return spec


def tool_catalogue() -> list[dict[str, Any]]:
    return [
        {
            "name": s.name,
            "description": s.description,
            "input_schema": s.input_model.model_json_schema(),
            "output_fields": list(s.output_fields),
            "required_scopes": sorted(s.required_scopes),
            "side_effect": s.side_effect,
            "timeout_seconds": s.timeout_seconds,
            "idempotent": s.idempotent,
            "requires_approval": s.requires_approval,
        }
        for s in TOOL_REGISTRY.values()
    ]
