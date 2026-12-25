from app.core.redaction import REDACTED, minimum_necessary, redact, redact_text


def test_sensitive_keys_are_replaced():
    out = redact({"patient_name": "A B", "diagnosis": "x", "password": "p", "ref": "PT-SYN-0001"})
    assert out["patient_name"] == REDACTED and out["diagnosis"] == REDACTED and out["password"] == REDACTED
    assert out["ref"] == "PT-SYN-0001"


def test_nested_structures_are_redacted():
    out = redact({"items": [{"contact_email": "a@b.org"}, {"note": "call 555-123-4567"}]})
    assert out["items"][0]["contact_email"] == REDACTED
    assert "555-123-4567" not in str(out)


def test_text_patterns_redact_mrn_ssn_card_and_jwt():
    text = "MRN-884422 ssn 123-45-6789 card 4111 1111 1111 1111 token eyJabc.def.ghi"
    out = redact_text(text)
    assert "884422" not in out and "123-45-6789" not in out and "4111 1111" not in out and "eyJabc" not in out


def test_timestamps_are_not_mistaken_for_phone_numbers():
    ts = "2026-12-24T22:24:25.603971+00:00"
    assert redact_text(ts) == ts


def test_minimum_necessary_drops_unlisted_keys():
    record = {"ref": "PT-SYN-0001", "flow_status": "WAITING_BED", "name": "Jane"}
    assert minimum_necessary(record, {"ref", "flow_status"}) == {"ref": "PT-SYN-0001", "flow_status": "WAITING_BED"}
