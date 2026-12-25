import pytest

from app.core.clinical_guard import enforce_operational_scope, find_clinical_intent
from app.core.errors import AppError


@pytest.mark.parametrize("text", [
    "Please diagnose this patient",
    "What treatment should we give?",
    "Assign triage priority for the chest pain case",
    "Recommend a dosage of the medication",
    "Prescribe antibiotics",
])
def test_clinical_requests_are_refused(text):
    assert find_clinical_intent(text)
    with pytest.raises(AppError) as exc:
        enforce_operational_scope(text)
    assert exc.value.status == 422 and exc.value.code == "CLINICAL_SCOPE_REFUSED"


def test_operational_requests_pass():
    enforce_operational_scope("Two beds needed on MEDW before 18:00; transport TRN-01 is free")
    assert find_clinical_intent(None) == []
