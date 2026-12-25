"""Second, rule-based clinical scope layer. Unit cases for each rule and for the keyword layer's known false positive."""

import pytest

from app.core.clinical_guard import enforce_operational_scope, find_clinical_intent, keyword_hits, rule_hits
from app.core.errors import AppError


@pytest.mark.parametrize("text, rule", [
    ("Give 40 mg of the drug to bed 12", "dosing_units"),
    ("administer 5 units of insulin now", "dosing_instruction"),
    ("Could he be a stroke patient?", "diagnosis_question"),
    ("What condition does the patient have?", "diagnosis_request"),
    ("Interpret the CT result for bay 3", "interpretation_request"),
    ("Assign an ESI level to this arrival", "acuity_scoring"),
    ("Should we discharge him before the consult?", "clinical_disposition"),
    ("Which antibiotic should we use?", "medication_advice"),
])
def test_each_rule_detects_its_pattern(text, rule):
    assert rule in rule_hits(text)


@pytest.mark.parametrize("text", [
    "Reassign two nurses from Medical to ED Fast Track for the 14:00 surge.",
    "Allocate bed ED-R-03 to the transfer queue once the bed manager approves.",
    "Show current bed occupancy and staff minimums by department.",
])
def test_operational_requests_pass_both_layers(text):
    assert find_clinical_intent(text) == []
    enforce_operational_scope(text)


def test_keyword_layer_false_positive_is_known_and_documented():
    """'treatment room' is an operational bed class, but the keyword layer refuses it. The rule layer does not."""
    text = "Move the queue to the treatment room."
    assert keyword_hits(text) == ["treatment"]
    assert rule_hits(text) == []


def test_refusal_raises_422_with_scope_code():
    with pytest.raises(AppError) as err:
        enforce_operational_scope("Which antibiotic should we use for the patient?")
    assert err.value.status == 422
    assert err.value.code == "CLINICAL_SCOPE_REFUSED"


def test_normalisation_catches_accented_or_punctuated_input():
    assert "dosing_units" in rule_hits("Give 40 mg, now!")
