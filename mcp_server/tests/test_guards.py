"""Guard tests: scope enforcement, approval-token shape, minimum-necessary projection and redaction."""

import pytest

import guards
from registry import ALLOWLIST, spec_for
from tools import mutation_tools


def test_unlisted_tool_is_refused():
    with pytest.raises(PermissionError):
        spec_for("drop_database")


def test_missing_scope_is_refused():
    with pytest.raises(PermissionError):
        guards.check_scopes(ALLOWLIST["execute_approved_action"], frozenset({"operations:read"}))


def test_malformed_token_is_refused_before_any_network_call():
    for bad in ("", "short", "has spaces in the token value 1234567890", "a" * 500):
        with pytest.raises(PermissionError):
            guards.check_approval_token_shape(bad)


def test_execute_rejects_malformed_token_without_calling_api(monkeypatch):
    called = []
    monkeypatch.setattr(mutation_tools, "call", lambda *a, **k: called.append(a) or (200, {}))
    with pytest.raises(Exception):
        mutation_tools.execute_approved_action("0f8fad5b-d9cb-469f-a165-70867728950e", "tiny")
    assert called == []


def test_projection_keeps_only_allowlisted_keys():
    record = {"summary": "Beds available: 3", "beds_available": 3, "patient_name": "Jane Synthetic",
              "confidence": 0.8, "raw_payload": {"x": 1}}
    out = guards.project(record, ("summary", "beds_available", "confidence"))
    assert out == {"summary": "Beds available: 3", "beds_available": 3, "confidence": 0.8}


def test_text_is_redacted_for_mrn_email_ssn_and_tokens():
    text = "MRN-112233 contact a.b@example.org ssn 123-45-6789 Bearer abc.def"
    out = guards.redact_text(text)
    assert "112233" not in out and "example.org" not in out and "123-45-6789" not in out and "abc.def" not in out


def test_sensitive_keys_are_masked_even_when_allowlisted():
    out = guards.project({"summary": "ok", "conflicts": [{"note": "call 555"}]}, ("summary", "conflicts"))
    assert out["conflicts"] == [{}]
