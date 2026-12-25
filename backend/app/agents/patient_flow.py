"""Patient Flow Coordinator Agent: finds operational bottlenecks and their dependencies.

Operational thresholds only. This agent does not assess clinical status or priority."""

from __future__ import annotations

from app.agents.common import evidence
from app.agents.situation_awareness import find_conflicts
from app.domain.operational import OperationalData
from app.domain.schemas import BottleneckFinding, BottleneckReport

CLEANING_BACKLOG_THRESHOLD = 3
DIAGNOSTIC_WAIT_THRESHOLD_MIN = 45
TRANSFER_WAIT_THRESHOLD_MIN = 120
BED_WAIT_QUEUE_THRESHOLD = 3


async def run(data: OperationalData) -> BottleneckReport:
    findings: list[BottleneckFinding] = []
    conflicts = find_conflicts(data)
    cleaning = [b for b in data.beds if b.status == "CLEANING" and b.code not in conflicts]
    if len(cleaning) >= CLEANING_BACKLOG_THRESHOLD:
        findings.append(BottleneckFinding(
            code="BED_CLEANING_BACKLOG", severity="high",
            description=f"{len(cleaning)} beds are in cleaning; turnaround limits bed availability.",
            evidence_refs=[f"bed:{b.code}" for b in cleaning],
        ))

    waiting_bed = [e for e in data.encounters if e.flow_status == "WAITING_BED"]
    if len(waiting_bed) >= BED_WAIT_QUEUE_THRESHOLD:
        findings.append(BottleneckFinding(
            code="BED_WAIT_QUEUE", severity="high",
            description=f"{len(waiting_bed)} encounters are waiting for a bed.",
            depends_on=["BED_CLEANING_BACKLOG"] if cleaning else [],
            evidence_refs=[f"encounter:{e.ref}" for e in waiting_bed],
        ))

    for q in data.queues:
        if q.avg_wait_minutes >= DIAGNOSTIC_WAIT_THRESHOLD_MIN:
            findings.append(BottleneckFinding(
                code="DIAGNOSTIC_QUEUE_DELAY", severity="medium",
                description=f"{q.modality} average wait is {q.avg_wait_minutes} minutes with {q.queue_length} queued.",
                evidence_refs=[f"queue:{q.modality}"],
            ))

    waiting_transfer = [e for e in data.encounters if e.flow_status == "WAITING_TRANSFER"
                        and e.wait_minutes >= TRANSFER_WAIT_THRESHOLD_MIN]
    if waiting_transfer:
        findings.append(BottleneckFinding(
            code="TRANSFER_WAIT", severity="high",
            description=f"{len(waiting_transfer)} transfer(s) have waited at least {TRANSFER_WAIT_THRESHOLD_MIN} minutes.",
            depends_on=["TRANSPORT_CAPACITY"],
            evidence_refs=[f"encounter:{e.ref}" for e in waiting_transfer],
        ))

    shortfalls: dict[tuple[str, str], int] = {}
    for s in data.staff:
        if s.on_shift < s.required:
            shortfalls[(s.department_code, s.role)] = s.required - s.on_shift
    for (dept, role), gap in sorted(shortfalls.items()):
        findings.append(BottleneckFinding(
            code="STAFF_SHORTFALL", severity="medium",
            description=f"{dept} {role} on shift is {gap} below the required minimum.",
            evidence_refs=[f"staff:{dept}:{role}"],
        ))

    refs = [evidence("queue_feed", "RIS-sandbox", "RIS-sandbox", data.as_of, data)]
    stale = sorted({q.source for q in data.queues if data.is_stale(q.observed_at)})
    uncertainty = [] if not stale else [f"Stale diagnostic feed: {', '.join(stale)}"]
    confidence = 0.85 if not stale else 0.6
    return BottleneckReport(
        confidence=confidence, uncertainty=uncertainty, evidence=refs, stale_sources=stale, findings=findings,
    )
