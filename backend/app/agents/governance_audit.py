"""Governance & Audit Agent: checks completeness, approval gating, disclosure of stale data and traceability.
It reports findings; it cannot approve, override clinical authority or change any state."""

from __future__ import annotations

from app.core.clinical_guard import find_clinical_intent
from app.core.policy import APPROVER_ROLE_FOR_ACTION
from app.domain.operational import OperationalData
from app.domain.schemas import AgentOutput, GovernanceReport


async def run(
    *,
    actions: list[dict],
    outputs: dict[str, AgentOutput | dict],
    audit_event_count: int,
    data: OperationalData,
) -> GovernanceReport:
    checks: dict[str, bool] = {}
    notes: list[str] = []

    checks["consequential_actions_require_approval"] = all(a.get("requires_approval", False) for a in actions)
    checks["approver_role_defined_for_actions"] = all(a["action_type"] in APPROVER_ROLE_FOR_ACTION for a in actions)

    texts: list[str] = []
    for out in outputs.values():
        data_obj = out.model_dump() if isinstance(out, AgentOutput) else out
        texts.append(str(data_obj.get("summary", "")))
    clinical_hits = sorted({h for t in texts for h in find_clinical_intent(t)})
    checks["no_clinical_recommendation_in_outputs"] = not clinical_hits
    if clinical_hits:
        notes.append(f"Clinical terms found in agent text: {', '.join(clinical_hits)}")

    stale = [b.source for b in data.beds if data.is_stale(b.observed_at)]
    situation = outputs.get("situation_awareness")
    disclosed = True
    if stale:
        disclosed = bool(situation) and any("Stale" in u for u in (situation.uncertainty if isinstance(situation, AgentOutput) else situation.get("uncertainty", [])))
    checks["stale_sources_disclosed"] = disclosed
    checks["every_output_has_evidence_or_uncertainty"] = all(
        (o.evidence or o.uncertainty) if isinstance(o, AgentOutput) else True for o in outputs.values()
    )
    checks["traceability_events_recorded"] = audit_event_count > 0

    passed = all(checks.values())
    if not passed:
        notes.append("One or more governance checks failed; coordinator review required.")
    return GovernanceReport(
        confidence=0.95 if passed else 0.5,
        uncertainty=[] if passed else ["Governance findings require human review."],
        evidence=[],
        checks=checks,
        passed=passed,
        notes=notes,
    )
