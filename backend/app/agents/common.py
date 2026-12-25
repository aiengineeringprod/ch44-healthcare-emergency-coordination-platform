"""Shared helpers for agent outputs: evidence construction and freshness."""

from __future__ import annotations

from datetime import datetime

from app.domain.operational import OperationalData
from app.domain.schemas import Evidence, Provenance


def evidence(ref_type: str, ref_id: str, source: str, observed_at: datetime, data: OperationalData) -> Evidence:
    return Evidence(
        ref_type=ref_type,
        ref_id=ref_id,
        freshness_minutes=round(data.freshness_minutes(observed_at), 1),
        provenance=Provenance(source=source, event_time=observed_at, ingested_at=data.as_of),
    )
