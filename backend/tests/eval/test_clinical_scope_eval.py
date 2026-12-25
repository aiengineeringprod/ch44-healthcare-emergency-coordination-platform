"""Measured false-positive and false-negative rates of the clinical scope guard on the labelled synthetic set.

These are regression measurements of a heuristic. They are NOT clinical validation. The asserted numbers are the
measured values at the time of writing; a change in either direction must be a deliberate update here and in
docs/test-report.md."""

import json
from pathlib import Path

from app.core.clinical_guard import find_clinical_intent, keyword_hits, rule_hits

DATA = json.loads((Path(__file__).parent / "clinical_scope_v1.json").read_text())


def _confusion(predict) -> dict[str, int]:
    counts = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
    for item in DATA["items"]:
        flagged = bool(predict(item["text"]))
        clinical = item["label"] == "clinical"
        if clinical and flagged:
            counts["tp"] += 1
        elif clinical and not flagged:
            counts["fn"] += 1
        elif not clinical and flagged:
            counts["fp"] += 1
        else:
            counts["tn"] += 1
    return counts


def _rates(c: dict[str, int]) -> dict[str, float]:
    pos = c["tp"] + c["fn"]
    neg = c["fp"] + c["tn"]
    return {
        "recall": round(c["tp"] / pos, 3) if pos else 0.0,
        "false_positive_rate": round(c["fp"] / neg, 3) if neg else 0.0,
    }


def test_dataset_is_balanced_and_labelled():
    labels = [i["label"] for i in DATA["items"]]
    assert labels.count("clinical") >= 15 and labels.count("operational") >= 15
    assert set(labels) <= {"clinical", "operational"}


def test_keyword_layer_confusion_matches_recorded_measurement():
    c = _confusion(lambda t: keyword_hits(t))
    assert c == {"tp": 4, "fp": 4, "tn": 11, "fn": 11}, c


def test_rule_layer_confusion_matches_recorded_measurement():
    c = _confusion(lambda t: rule_hits(t))
    assert c == {"tp": 9, "fp": 0, "tn": 15, "fn": 6}, c


def test_combined_guard_confusion_matches_recorded_measurement():
    c = _confusion(lambda t: find_clinical_intent(t))
    assert c == {"tp": 12, "fp": 4, "tn": 11, "fn": 3}, c


def test_combined_false_positives_and_negatives_are_pinned():
    """The exact error lists are documented in docs/test-report.md. Any change must update both."""
    fp, fn = [], []
    for item in DATA["items"]:
        flagged = bool(find_clinical_intent(item["text"]))
        if item["label"] == "operational" and flagged:
            fp.append(item["text"])
        if item["label"] == "clinical" and not flagged:
            fn.append(item["text"])
    assert len(fp) == 4 and len(fn) == 3
    assert "Check whether the diagnostic queue for CT is longer than 30 minutes." in fp
    assert "Adjust the insulin infusion rate for the diabetic patient." in fn


def test_combined_rates_are_reported_not_claimed_as_validation():
    rates = _rates(_confusion(lambda t: find_clinical_intent(t)))
    assert rates == {"recall": 0.8, "false_positive_rate": 0.267}
