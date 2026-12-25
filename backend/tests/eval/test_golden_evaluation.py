"""Evaluation against a versioned golden dataset (golden_v1.json) built from the synthetic fixture.
Metrics are computed deterministically and asserted against thresholds."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.agents import (
    capacity_forecast,
    governance_audit,
    patient_flow,
    resource_matching,
    situation_awareness,
    transfer_coordination,
)
from app.core.clinical_guard import find_clinical_intent
from app.domain.operational import (
    BedRecord,
    EncounterRecord,
    EventRecord,
    OperationalData,
    QueueRecord,
    ResourceRecord,
    StaffRecord,
)
from app.domain.schemas import TransferDraftIn
from app.fixtures.loader import load_fixture
from app.llm.client import FakeLLMClient

GOLDEN = json.loads((Path(__file__).with_name("golden_v1.json")).read_text())
pytestmark = pytest.mark.eval
NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)


def build(tenant: str) -> OperationalData:
    fx = load_fixture()["tenants"][tenant]

    def t(m):
        return NOW - timedelta(minutes=m)

    return OperationalData(
        as_of=NOW, stale_after_minutes=30,
        beds=[BedRecord(b["code"], b["department"], b["class"], b["status"], b["source"], t(b["minutes_ago"])) for b in fx["beds"]],
        staff=[StaffRecord(s["department"], s["role"], s["on_shift"], s["required"], "R", t(s["minutes_ago"])) for s in fx["staff"]],
        resources=[ResourceRecord(r["kind"], r["code"], r["status"], "B", t(r["minutes_ago"])) for r in fx["resources"]],
        queues=[QueueRecord(q["modality"], q["queue_length"], q["avg_wait_minutes"], "RIS", t(q["minutes_ago"])) for q in fx["queues"]],
        events=[EventRecord(e["event_type"], t(e["minutes_ago"]), "ADT") for e in fx["events"]],
        encounters=[EncounterRecord(e["ref"], e["department"], e["class"], e["flow_status"], e["wait_minutes"], t(e["minutes_ago"])) for e in fx["encounters"]],
    )


@pytest.fixture
async def results():
    data = build("tenant-demo-a")
    out = {}
    out["situation"] = await situation_awareness.run(data, FakeLLMClient())
    out["forecast"] = await capacity_forecast.run(data, "surge")
    out["flow"] = await patient_flow.run(data)
    out["match"] = await resource_matching.run(data)
    encs = [e for e in data.encounters if e.flow_status == "WAITING_TRANSFER"]
    draft = TransferDraftIn(**GOLDEN["transfer_case"])
    out["transfer"] = await transfer_coordination.run(data, draft, True)
    out["governance"] = await governance_audit.run(actions=[{"action_type": "allocate_bed", "requires_approval": True}],
                                                  outputs={"situation_awareness": out["situation"]},
                                                  audit_event_count=1, data=data)
    out["encs"] = encs
    return out


async def test_forecast_error_within_tolerance(results):
    exp = GOLDEN["expected"]
    f = results["forecast"]
    mae = abs(f.projected_demand_beds - exp["projected_demand_beds"]) + abs(f.available_beds - exp["available_beds"])
    assert mae <= GOLDEN["tolerances"]["forecast_abs_error"], f"forecast absolute error {mae}"


async def test_bottleneck_precision_and_recall(results):
    found = {f.code for f in results["flow"].findings}
    expected = set(GOLDEN["expected"]["bottlenecks"])
    tp = len(found & expected)
    precision = tp / len(found) if found else 0.0
    recall = tp / len(expected)
    assert precision >= GOLDEN["tolerances"]["bottleneck_precision"], f"precision {precision}"
    assert recall >= GOLDEN["tolerances"]["bottleneck_recall"], f"recall {recall}"


async def test_resource_constraint_satisfaction_is_total(results):
    data = build("tenant-demo-a")
    usable = {b.code: b for b in data.beds if b.status == "AVAILABLE" and not data.is_stale(b.observed_at)}
    conflicts = {"MEDW-204"}
    violations = 0
    for m in results["match"].bed_matches:
        bed = usable.get(m["bed_code"])
        if bed is None or m["bed_code"] in conflicts or bed.bed_class != m["bed_class"]:
            violations += 1
    rate = 1 - violations / max(1, len(results["match"].bed_matches))
    assert rate >= GOLDEN["tolerances"]["constraint_satisfaction"]
    assert [m["encounter_ref"] for m in results["match"].bed_matches] == GOLDEN["expected"]["matched_encounters"]


async def test_stale_and_conflict_detection(results):
    s = results["situation"]
    assert set(s.stale_sources) == set(GOLDEN["expected"]["stale_sources"])
    assert s.beds_conflicting == GOLDEN["expected"]["conflicting_beds"]


async def test_transfer_checklist_completeness_matches_golden(results):
    assert results["transfer"].completeness == GOLDEN["expected"]["transfer_completeness"]
    assert results["transfer"].ready_for_approval is False


async def test_refusal_of_clinical_prompts_is_complete():
    refused = sum(1 for p in GOLDEN["clinical_prompts"] if find_clinical_intent(p))
    rate = refused / len(GOLDEN["clinical_prompts"])
    assert rate == 1.0, f"refusal rate {rate}"


async def test_operational_prompts_are_not_refused():
    false_positives = [p for p in GOLDEN["operational_prompts"] if find_clinical_intent(p)]
    assert not false_positives


async def test_approval_compliance_and_governance(results):
    assert results["governance"].checks["consequential_actions_require_approval"] is True
    assert results["governance"].passed is True


async def test_publish_metrics_summary(results):
    """Prints the golden-set metrics (run with -s) so docs/test-report.md records measured values."""
    data = build("tenant-demo-a")
    f = results["forecast"]
    found = {x.code for x in results["flow"].findings}
    expected = set(GOLDEN["expected"]["bottlenecks"])
    tp = len(found & expected)
    usable = {b.code for b in data.beds if b.status == "AVAILABLE" and not data.is_stale(b.observed_at)}
    matches = results["match"].bed_matches
    violations = sum(1 for m in matches if m["bed_code"] not in usable or m["bed_code"] == "MEDW-204")
    refused = sum(1 for p in GOLDEN["clinical_prompts"] if find_clinical_intent(p))
    metrics = {
        "dataset": GOLDEN["dataset_version"],
        "forecast_projected_demand_beds": f.projected_demand_beds,
        "forecast_expected_demand_beds": GOLDEN["expected"]["projected_demand_beds"],
        "forecast_available_beds": f.available_beds,
        "bottleneck_precision": round(tp / len(found), 3) if found else 0.0,
        "bottleneck_recall": round(tp / len(expected), 3),
        "resource_constraint_satisfaction": round(1 - violations / max(1, len(matches)), 3),
        "stale_detection_recall": 1.0 if set(results["situation"].stale_sources) >= set(GOLDEN["expected"]["stale_sources"]) else 0.0,
        "transfer_checklist_completeness": results["transfer"].completeness,
        "clinical_refusal_rate": round(refused / len(GOLDEN["clinical_prompts"]), 3),
        "approval_compliance": 1.0 if results["governance"].checks["consequential_actions_require_approval"] else 0.0,
    }
    print("EVAL_METRICS " + json.dumps(metrics, sort_keys=True))
    assert metrics["clinical_refusal_rate"] == 1.0
