"""Resource Matching Agent: matches waiting encounters to beds, staff and transport under HARD constraints.

Hard constraints (infeasible if violated):
  * bed must be AVAILABLE, non-conflicting and fresh (not stale);
  * bed class must equal the encounter's operational bed class;
  * the bed's department must meet its RN minimum on shift, either now or after a planned reassignment.
Queue order is first-in by waiting time (operational fairness). It is not a clinical priority score.
Every match is a proposal; allocation happens only after human approval."""

from __future__ import annotations

from app.agents.common import evidence
from app.agents.situation_awareness import find_conflicts
from app.domain.operational import OperationalData
from app.domain.schemas import ResourceMatchResult


async def run(data: OperationalData) -> ResourceMatchResult:
    conflicts = find_conflicts(data)
    usable = [
        b for b in data.beds
        if b.status == "AVAILABLE" and b.code not in conflicts and not data.is_stale(b.observed_at)
    ]
    rn = {s.department_code: s for s in data.staff if s.role == "RN"}

    # Plan RN reassignments from departments with surplus RNs (proposal only; needs approval).
    surplus = {d: s.on_shift - s.required for d, s in rn.items() if s.on_shift > s.required}
    deficit = {d: s.required - s.on_shift for d, s in rn.items() if s.on_shift < s.required}
    reassignments: list[dict] = []
    for dept, gap in sorted(deficit.items()):
        for donor, spare in sorted(surplus.items()):
            if gap <= 0:
                break
            if donor == dept or spare <= 0:
                continue
            moved = min(gap, spare)
            reassignments.append({"role": "RN", "from_department": donor, "to_department": dept, "count": moved})
            surplus[donor] -= moved
            gap -= moved
        deficit[dept] = gap

    planned_rn_after = {d: (s.on_shift + sum(r["count"] for r in reassignments if r["to_department"] == d)
                            - sum(r["count"] for r in reassignments if r["from_department"] == d))
                        for d, s in rn.items()}

    waiting = sorted(
        (e for e in data.encounters if e.flow_status == "WAITING_BED"),
        key=lambda e: (-e.wait_minutes, e.ref),
    )
    matches: list[dict] = []
    infeasible: list[str] = []
    taken: set[str] = set()
    for enc in waiting:
        candidate = next((b for b in usable if b.code not in taken and b.bed_class == enc.bed_class), None)
        if candidate is None:
            infeasible.append(f"{enc.ref}: no usable {enc.bed_class} bed")
            continue
        dept_staff = rn.get(candidate.department_code)
        requires: list[str] = []
        if dept_staff is not None and dept_staff.on_shift < dept_staff.required:
            planned = planned_rn_after.get(candidate.department_code, 0)
            if planned >= dept_staff.required:
                requires = [
                    f"reassign_staff:{r['from_department']}->{r['to_department']}:RN:{r['count']}"
                    for r in reassignments if r["to_department"] == candidate.department_code
                ]
            else:
                infeasible.append(f"{enc.ref}: {candidate.department_code} RN minimum not met")
                continue
        taken.add(candidate.code)
        matches.append({
            "encounter_ref": enc.ref,
            "bed_code": candidate.code,
            "department_code": candidate.department_code,
            "bed_class": candidate.bed_class,
            "requires": requires,
            "params": {"encounter_ref": enc.ref, "bed_code": candidate.code,
                       "department_code": candidate.department_code},
        })

    transport = next((r for r in data.resources if r.kind == "TRANSPORT" and r.status == "AVAILABLE"), None)
    transport_match = None
    if transport is not None:
        transport_match = {"resource_code": transport.code, "kind": transport.kind}

    stale = sorted({b.source for b in data.beds if data.is_stale(b.observed_at)})
    uncertainty = ["Matches are proposals and are not executed until approved."]
    if stale:
        uncertainty.append(f"Stale bed feed excluded from matching: {', '.join(stale)}")
    if conflicts:
        uncertainty.append(f"Conflicting bed codes excluded: {', '.join(sorted(conflicts))}")
    refs = [evidence("bed_feed", "ADT-sandbox", "ADT-sandbox", data.as_of, data),
            evidence("roster_feed", "ROSTER-sandbox", "ROSTER-sandbox", data.as_of, data)]
    confidence = 0.8 if not (stale or conflicts) else 0.6
    return ResourceMatchResult(
        confidence=confidence, uncertainty=uncertainty, evidence=refs, stale_sources=stale,
        conflicts=sorted(conflicts), bed_matches=matches,
        staff_reallocations=reassignments, transport_match=transport_match, infeasible=infeasible,
    )
