"""Capacity forecasts: deterministic, operational, and always labelled with uncertainty."""

from datetime import UTC, datetime

from fastapi import APIRouter, Query

from app.agents import capacity_forecast
from app.api.deps import CurrentPrincipal, DbSession, require
from app.core.audit import Actor, record_audit
from app.core.config import get_settings
from app.db.repositories import load_operational_data
from app.domain.schemas import CapacityForecastResult

router = APIRouter(prefix="/v1/capacity", tags=["capacity"])


@router.post("/forecasts", response_model=CapacityForecastResult, summary="Compute a near-term capacity forecast",
             dependencies=[require("operations:read")])
async def create_forecast(principal: CurrentPrincipal, session: DbSession,
                          scenario: str = Query(default="surge", pattern="^(surge|baseline)$")) -> CapacityForecastResult:
    settings = get_settings()
    data = await load_operational_data(session, principal.tenant_id, datetime.now(UTC),
                                       settings.stale_after_minutes)
    result = await capacity_forecast.run(data, scenario)
    await record_audit(session, tenant_id=principal.tenant_id, actor=Actor(principal.subject, principal.role),
                       action="capacity.forecast.computed", resource_type="capacity_forecast", resource_id=scenario,
                       outcome="computed", details={"pressure_index": result.pressure_index,
                                                    "beds_short": result.beds_short})
    await session.commit()
    return result
