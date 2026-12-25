"""Transfer Coordination Agent: prepares a transfer request and checks operational completeness.

It never decides whether a transfer is clinically appropriate. Clinician approval is always required and is
recorded as an open item until a clinician approver decides."""

from __future__ import annotations

from app.agents.common import evidence
from app.domain.operational import OperationalData
from app.domain.schemas import TransferChecklist, TransferDraftIn

CHECKLIST_LABELS = {
    "encounter_in_transfer_queue": "Encounter is in the transfer queue",
    "receiving_capability_confirmed": "Receiving facility confirmed capability",
    "transport_booked": "Transport booked",
    "records_packet_ready": "Minimum-necessary records packet ready",
    "clinician_approval": "Clinician approval recorded",
}


async def run(data: OperationalData, transfer: TransferDraftIn | None, transport_available: bool) -> TransferChecklist:
    if transfer is None:
        return TransferChecklist(
            confidence=1.0,
            uncertainty=["No transfer requested for this run."],
            evidence=[],
            items={},
            missing=[],
            completeness=0.0,
            ready_for_approval=False,
        )
    encounter = next((e for e in data.encounters if e.ref == transfer.encounter_ref), None)
    items = {
        "encounter_in_transfer_queue": bool(encounter and encounter.flow_status == "WAITING_TRANSFER"),
        "receiving_capability_confirmed": transfer.receiving_capability_confirmed,
        "transport_booked": transfer.transport_booked or False,
        "records_packet_ready": transfer.records_packet_ready,
        "clinician_approval": False,
    }
    notes: list[str] = []
    if not transfer.transport_booked and transport_available:
        notes.append("A transport resource is available; booking is still required before submission.")
    missing = [CHECKLIST_LABELS[k] for k, v in items.items() if not v]
    done = sum(1 for v in items.values() if v)
    completeness = round(done / len(items), 2)
    ready = all(v for k, v in items.items() if k != "clinician_approval")
    refs = []
    if encounter is not None:
        refs.append(evidence("encounter", encounter.ref, "ADT-sandbox", encounter.observed_at, data))
    return TransferChecklist(
        confidence=0.9 if encounter else 0.5,
        uncertainty=notes + ([] if encounter else [f"Encounter {transfer.encounter_ref} not found in the snapshot."]),
        evidence=refs,
        encounter_ref=transfer.encounter_ref,
        destination_facility_code=transfer.destination_facility_code,
        items=items,
        missing=missing,
        completeness=completeness,
        ready_for_approval=ready,
        clinician_approval_required=True,
    )
