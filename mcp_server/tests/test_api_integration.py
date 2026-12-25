"""Integration: MCP tools against the running coordination API (real database). No external system is contacted."""

import pytest

from tools import mutation_tools, read_tools

pytestmark = pytest.mark.integration


def test_situation_summary_has_no_patient_fields():
    out = read_tools.get_situation_summary()
    assert "error" not in out, out
    assert set(out) <= {"summary", "beds_available", "beds_occupied", "beds_cleaning", "confidence",
                        "stale_sources", "conflicts", "uncertainty"}
    assert "PT-SYN" not in str(out)


def test_bed_availability_is_counts_only():
    out = read_tools.get_bed_availability("MEDW")
    assert set(out) == {"beds_by_department"}
    for dept, statuses in out["beds_by_department"].items():
        assert dept == "MEDW" and all(isinstance(v, int) for v in statuses.values())


def test_proposal_is_accepted_and_nothing_is_executed():
    out = mutation_tools.request_coordination_proposal("MCP integration surge drill", "surge")
    assert out.get("run_id") and out["status"] in ("CREATED", "RUNNING", "AWAITING_APPROVAL")


def test_execute_with_unissued_token_is_refused_by_the_api():
    out = mutation_tools.execute_approved_action("0f8fad5b-d9cb-469f-a165-70867728950e",
                                                 "unissued-token-value-0123456789abcdef")
    assert out.get("error") in (403, 404, 409), out
