"""Read-only MCP tools (one file per tool group). Outputs pass through guards.project()."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from registry import ALLOWLIST, BedAvailabilityInput, TimelineInput
from guards import check_scopes, project
from api_client import call, granted_scopes


def get_situation_summary() -> dict:
    """Factual operational situation: counts, confidence, stale sources and conflicts. No patient data."""
    spec = ALLOWLIST["get_situation_summary"]
    check_scopes(spec, granted_scopes())
    status, body = call("GET", "/v1/operations/situation")
    if status != 200:
        return {"error": status, "detail": body.get("detail", "unavailable")}
    return project(body, spec.output_fields)


def get_bed_availability(department_code: str | None = None) -> dict:
    """Bed counts by department and status. Bed-level identifiers are withheld (minimum necessary)."""
    spec = ALLOWLIST["get_bed_availability"]
    check_scopes(spec, granted_scopes())
    BedAvailabilityInput(department_code=department_code)
    status, body = call("GET", "/v1/resources/availability")
    if status != 200:
        return {"error": status, "detail": body.get("detail", "unavailable")}
    counts = body.get("beds_by_department", {})
    if department_code:
        counts = {k: v for k, v in counts.items() if k == department_code}
    return {"beds_by_department": counts}


def get_incident_timeline(incident_id: Annotated[str, Field(pattern=r"^[0-9a-f-]{36}$")]) -> dict:
    """Audit timeline for one incident. Event details are withheld; only decision-level fields are returned."""
    spec = ALLOWLIST["get_incident_timeline"]
    check_scopes(spec, granted_scopes())
    TimelineInput(incident_id=incident_id)
    status, body = call("GET", f"/v1/incidents/{incident_id}/timeline")
    if status != 200:
        return {"error": status, "detail": body.get("detail", "unavailable")}
    events = [project(e, spec.output_fields) for e in body.get("events", [])]
    return {"chain_valid": body.get("chain_valid"), "events": events}
