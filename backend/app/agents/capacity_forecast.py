"""Capacity Forecast Agent: a transparent, deterministic estimate of near-term bed demand.

Method: admission requests in the last 120 minutes give an hourly arrival rate; a scenario multiplier is
applied over a 2-hour horizon. Demand is compared with usable AVAILABLE beds (stale and conflicting beds are
excluded). This is an operations estimate, not a clinical forecast."""

from __future__ import annotations

import math
from datetime import timedelta

from app.agents.common import evidence
from app.agents.situation_awareness import find_conflicts
from app.domain.operational import OperationalData
from app.domain.schemas import CapacityForecastResult

WINDOW_MINUTES = 120
HORIZON_HOURS = 2
SCENARIO_MULTIPLIER = {"surge": 1.5, "baseline": 1.0}


async def run(data: OperationalData, scenario: str = "surge") -> CapacityForecastResult:
    if scenario not in SCENARIO_MULTIPLIER:
        raise ValueError(f"unknown scenario {scenario}")
    window_start = data.as_of - timedelta(minutes=WINDOW_MINUTES)
    arrivals = [e for e in data.events if e.event_type == "ADMISSION_REQUEST" and e.event_time >= window_start]
    rate = len(arrivals) / (WINDOW_MINUTES / 60)
    projected = rate * HORIZON_HOURS * SCENARIO_MULTIPLIER[scenario]

    conflicts = find_conflicts(data)
    usable_available = [
        b for b in data.beds
        if b.status == "AVAILABLE" and b.code not in conflicts and not data.is_stale(b.observed_at)
    ]
    available = len(usable_available)
    short = max(0.0, math.ceil((projected - available) * 10) / 10)
    pressure = projected / max(available, 1)

    uncertainty = [
        "Deterministic moving-rate method; no seasonality or LOS model is applied.",
        "Cleaning beds are not counted as available until housekeeping confirms them.",
    ]
    confidence = min(0.9, 0.35 + 0.05 * len(arrivals))
    if len(arrivals) < 5:
        uncertainty.append("Fewer than five admission requests in the window; estimate is low-confidence.")

    refs = [evidence("event_window", f"ADMISSION_REQUEST:{WINDOW_MINUTES}m", "ADT-sandbox", data.as_of, data)]
    return CapacityForecastResult(
        confidence=round(confidence, 2),
        uncertainty=uncertainty,
        evidence=refs,
        scenario=scenario,
        horizon_hours=HORIZON_HOURS,
        arrival_rate_per_hour=round(rate, 2),
        projected_demand_beds=round(projected, 1),
        available_beds=available,
        beds_short=short,
        pressure_index=round(pressure, 2),
    )
