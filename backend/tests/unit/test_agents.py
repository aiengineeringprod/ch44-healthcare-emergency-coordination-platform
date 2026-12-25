from datetime import UTC, datetime, timedelta

import pytest

from app.agents import (
    capacity_forecast,
    governance_audit,
    patient_flow,
    resource_matching,
    situation_awareness,
    transfer_coordination,
)
from app.domain.operational import (
    BedRecord,
    EncounterRecord,
    EventRecord,
    OperationalData,
    QueueRecord,
    StaffRecord,
)
from app.domain.schemas import TransferDraftIn
from app.llm.client import FakeLLMClient

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)


def ago(m: float) -> datetime:
    return NOW - timedelta(minutes=m)


def base(**kw) -> OperationalData:
    d = OperationalData(as_of=NOW, stale_after_minutes=30)
    for k, v in kw.items():
        setattr(d, k, v)
    return d


def bed(code, status, source="ADT-sandbox", dept="MEDW", cls="GENERAL", mins=2):
    return BedRecord(code, dept, cls, status, source, ago(mins))


@pytest.mark.asyncio
async def test_situation_flags_stale_and_conflicting_beds():
    data = base(beds=[bed("B1", "AVAILABLE"), bed("B2", "OCCUPIED"), bed("B2", "AVAILABLE", "HK", mins=90)])
    snap = await situation_awareness.run(data, FakeLLMClient())
    assert snap.beds_conflicting == ["B2"]
    assert "HK" in snap.stale_sources
    assert snap.confidence < 0.95 and snap.uncertainty
    assert snap.beds_available == 1  # conflicting B2 excluded from counts


@pytest.mark.asyncio
async def test_situation_summary_is_grounded_in_facts():
    data = base(beds=[bed("B1", "AVAILABLE"), bed("B3", "OCCUPIED")])
    snap = await situation_awareness.run(data, FakeLLMClient())
    assert "Beds available: 1" in snap.summary and "Beds occupied: 1" in snap.summary


@pytest.mark.asyncio
async def test_forecast_arithmetic_and_stale_exclusion():
    events = [EventRecord("ADMISSION_REQUEST", ago(m), "ADT") for m in (5, 10, 20, 30, 40, 60, 90, 100)]
    beds = [bed("A", "AVAILABLE"), bed("B", "AVAILABLE"), bed("C", "AVAILABLE", mins=500)]
    out = await capacity_forecast.run(base(events=events, beds=beds), "surge")
    assert out.arrival_rate_per_hour == 4.0
    assert out.projected_demand_beds == 12.0  # 4/h * 2h * 1.5
    assert out.available_beds == 2  # stale bed excluded
    assert out.beds_short == 10.0


@pytest.mark.asyncio
async def test_forecast_rejects_unknown_scenario():
    with pytest.raises(ValueError):
        await capacity_forecast.run(base(), "apocalypse")


@pytest.mark.asyncio
async def test_bottlenecks_detect_cleaning_diagnostics_transfer_and_staff():
    beds = [bed(f"C{i}", "CLEANING", mins=3) for i in range(3)]
    encs = [EncounterRecord("PT-SYN-0009", "ED", "GENERAL", "WAITING_TRANSFER", 150, ago(2))]
    queues = [QueueRecord("CT", 14, 55, "RIS", ago(3))]
    staff = [StaffRecord("MEDW", "RN", 3, 5, "ROSTER", ago(3))]
    rep = await patient_flow.run(base(beds=beds, encounters=encs, queues=queues, staff=staff))
    codes = {f.code for f in rep.findings}
    assert {"BED_CLEANING_BACKLOG", "DIAGNOSTIC_QUEUE_DELAY", "TRANSFER_WAIT", "STAFF_SHORTFALL"} <= codes


@pytest.mark.asyncio
async def test_resource_matching_respects_class_and_staffing_constraints():
    beds = [bed("G1", "AVAILABLE", mins=2), bed("M1", "AVAILABLE", dept="MONU", cls="MONITORED", mins=2)]
    encs = [EncounterRecord("PT-SYN-0001", "ED", "GENERAL", "WAITING_BED", 95, ago(2)),
            EncounterRecord("PT-SYN-0003", "ED", "MONITORED", "WAITING_BED", 40, ago(2))]
    staff = [StaffRecord("MEDW", "RN", 3, 5, "R", ago(2)), StaffRecord("ED", "RN", 8, 6, "R", ago(2)),
             StaffRecord("MONU", "RN", 4, 4, "R", ago(2))]
    out = await resource_matching.run(base(beds=beds, encounters=encs, staff=staff))
    matched = {m["encounter_ref"]: m for m in out.bed_matches}
    assert matched["PT-SYN-0003"]["bed_code"] == "M1"
    assert matched["PT-SYN-0001"]["requires"] == ["reassign_staff:ED->MEDW:RN:2"]
    assert out.staff_reallocations == [{"role": "RN", "from_department": "ED", "to_department": "MEDW", "count": 2}]


@pytest.mark.asyncio
async def test_resource_matching_marks_infeasible_without_capacity_or_staff():
    encs = [EncounterRecord("PT-SYN-0002", "ED", "GENERAL", "WAITING_BED", 60, ago(2))]
    staff = [StaffRecord("MEDW", "RN", 1, 5, "R", ago(2))]
    out = await resource_matching.run(base(beds=[bed("G1", "AVAILABLE")], encounters=encs, staff=staff))
    assert out.bed_matches == [] and out.infeasible


@pytest.mark.asyncio
async def test_stale_or_conflicting_beds_never_match():
    beds = [bed("G1", "AVAILABLE", mins=120), bed("G2", "AVAILABLE"), bed("G2", "OCCUPIED", "HK")]
    encs = [EncounterRecord("PT-SYN-0002", "ED", "GENERAL", "WAITING_BED", 60, ago(2))]
    staff = [StaffRecord("MEDW", "RN", 5, 5, "R", ago(2))]
    out = await resource_matching.run(base(beds=beds, encounters=encs, staff=staff))
    assert out.bed_matches == []


@pytest.mark.asyncio
async def test_transfer_checklist_blocks_until_items_complete_and_never_auto_approves():
    encs = [EncounterRecord("PT-SYN-0004", "ED", "GENERAL", "WAITING_TRANSFER", 150, ago(2))]
    draft = TransferDraftIn(encounter_ref="PT-SYN-0004", destination_facility_code="RC-02",
                            receiving_capability_confirmed=True, transport_booked=False, records_packet_ready=True)
    out = await transfer_coordination.run(base(encounters=encs), draft, True)
    assert not out.ready_for_approval and out.clinician_approval_required
    assert out.items["clinician_approval"] is False
    full = draft.model_copy(update={"transport_booked": True})
    ok = await transfer_coordination.run(base(encounters=encs), full, True)
    assert ok.ready_for_approval and ok.completeness == 0.8


@pytest.mark.asyncio
async def test_governance_flags_clinical_language_in_agent_text():
    snap = await situation_awareness.run(base(beds=[bed("B1", "AVAILABLE")]), FakeLLMClient())
    snap.summary = "Recommend treatment with a dosage increase"
    rep = await governance_audit.run(actions=[{"action_type": "allocate_bed", "requires_approval": True}],
                                     outputs={"situation_awareness": snap}, audit_event_count=1, data=base())
    assert rep.checks["no_clinical_recommendation_in_outputs"] is False and not rep.passed
