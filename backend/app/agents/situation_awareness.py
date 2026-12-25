"""Situation Awareness Agent: summarises the operational state from approved feeds and flags stale or
conflicting records. Conflicting bed codes are excluded from counts rather than resolved silently."""

from __future__ import annotations

from collections import defaultdict

from app.agents.common import evidence
from app.domain.operational import OperationalData
from app.domain.schemas import SituationSnapshot
from app.llm.client import LLMClient, wrap_untrusted

SYSTEM_PROMPT = (
    "You summarise hospital operational facts for a coordinator. Use only the facts given. "
    "Do not diagnose, triage or recommend treatment."
)


def find_conflicts(data: OperationalData) -> dict[str, list[str]]:
    by_code: dict[str, set[str]] = defaultdict(set)
    sources: dict[str, list[str]] = defaultdict(list)
    for bed in data.beds:
        by_code[bed.code].add(bed.status)
        sources[bed.code].append(bed.source)
    return {code: sorted(srcs) for code, srcs in sources.items() if len(by_code[code]) > 1}


async def run(data: OperationalData, llm: LLMClient) -> SituationSnapshot:
    conflicts = find_conflicts(data)
    usable = [b for b in data.beds if b.code not in conflicts]
    stale_beds = [b for b in data.beds if data.is_stale(b.observed_at)]
    stale_sources = sorted({b.source for b in stale_beds})

    counts = {s: sum(1 for b in usable if b.status == s) for s in ("AVAILABLE", "OCCUPIED", "CLEANING")}
    waiting_bed = sum(1 for e in data.encounters if e.flow_status == "WAITING_BED")
    waiting_transfer = sum(1 for e in data.encounters if e.flow_status == "WAITING_TRANSFER")

    facts = [
        f"Beds available: {counts['AVAILABLE']}",
        f"Beds occupied: {counts['OCCUPIED']}",
        f"Beds cleaning: {counts['CLEANING']}",
        f"Conflicting bed records excluded: {len(conflicts)}",
        f"Encounters waiting for a bed: {waiting_bed}",
        f"Encounters waiting for transfer: {waiting_transfer}",
    ]
    facts_text = "\n".join(facts)
    narrative = await llm.complete(
        system=SYSTEM_PROMPT,
        user=wrap_untrusted("operational-snapshot", facts_text) + "\n" + "Summarise the facts above.",
    )
    summary = narrative.strip() or facts_text

    uncertainty: list[str] = []
    confidence = 0.95
    if stale_sources:
        uncertainty.append(f"Stale feed(s) older than {data.stale_after_minutes} minutes: {', '.join(stale_sources)}")
        confidence -= 0.2
    if conflicts:
        uncertainty.append("Bed status conflicts across feeds: " + ", ".join(sorted(conflicts)))
        confidence -= 0.15

    refs = []
    seen: set[str] = set()
    for bed in data.beds:
        key = bed.source
        if key in seen:
            continue
        seen.add(key)
        refs.append(evidence("bed_feed", key, key, bed.observed_at, data))

    return SituationSnapshot(
        confidence=max(0.2, round(confidence, 2)),
        uncertainty=uncertainty,
        evidence=refs,
        stale_sources=stale_sources,
        conflicts=[f"{code}: {', '.join(srcs)}" for code, srcs in sorted(conflicts.items())],
        summary=summary,
        beds_available=counts["AVAILABLE"],
        beds_occupied=counts["OCCUPIED"],
        beds_cleaning=counts["CLEANING"],
        beds_conflicting=sorted(conflicts),
        encounters_waiting_bed=waiting_bed,
        encounters_waiting_transfer=waiting_transfer,
    )
