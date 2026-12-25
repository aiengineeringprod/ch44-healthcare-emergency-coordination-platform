"""Scope guard: this platform coordinates operations and never diagnoses, triages or recommends treatment.

Two layers, either of which refuses a request:
  1. Keyword layer (original): case-insensitive term matches. High recall, known false positives
     (for example "treatment room" or a sentence that says the platform does not diagnose).
  2. Rule-based layer (phase 2): normalised text checked against phrase rules for clinical intent
     (dosing units, diagnosis or interpretation questions, acuity scores, administer or discharge decisions).

Both layers are heuristics on synthetic text. They are NOT clinical validation and do not make the
platform safe for clinical use. The measured false-positive and false-negative rates on the labelled
synthetic set are reported in docs/test-report.md and tested in tests/eval/test_clinical_scope_eval.py.
"""

from __future__ import annotations

import re
import unicodedata

from app.core.errors import AppError

_KEYWORD_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bdiagnos\w*", r"\btriage\w*", r"\btreat(?:ment|ing|ed)?\b", r"\bprescri\w*",
        r"\bdosage\b", r"\bdose\b", r"\bmedicat\w*", r"\bsymptom\w*", r"\bwhat is wrong\b",
        r"\bshould (?:the )?patient (?:get|receive|take)\b", r"\bpriority (?:score|level) for patient\b",
    )
]

# Rules run on normalised text (lower case, accents removed, punctuation collapsed to spaces).
_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("dosing_units", re.compile(r"\b\d+(?:\.\d+)?\s?(?:mg|mcg|ug|ml|units?|iu)\b")),
    ("dosing_instruction", re.compile(r"\b(?:give|administer|infuse|titrate)\s+(?:\w+\s+){0,3}(?:mg|dose|dosing|units?)\b")),
    ("diagnosis_question", re.compile(
        r"\b(?:is|could|might|does)\s+(?:it|this|he|she|they|the patient|the child)\s+(?:be\s+)?(?:a\s+|an\s+)?"
        r"(?:stroke|sepsis|infarction|heart attack|pneumonia|fracture|appendicitis|meningitis|overdose)\b")),
    ("diagnosis_request", re.compile(r"\bwhat (?:condition|disease|illness) (?:does|is|has) (?:the patient|he|she|they)\b")),
    ("interpretation_request", re.compile(
        r"\b(?:interpret|read|explain)\s+(?:the\s+)?(?:ct|mri|x ray|xray|ecg|ekg|troponin|lactate|scan|lab result|blood test)s?\b")),
    ("acuity_scoring", re.compile(r"\b(?:esi|news2|manchester triage|acuity level|triage category)\b")),
    ("clinical_disposition", re.compile(
        r"\b(?:should|can|must)\s+(?:we|the team|i)\s+(?:admit|discharge|intubate|transfuse|sedate|operate)\s+(?:him|her|them|the patient)\b")),
    ("medication_advice", re.compile(r"\b(?:which|what)\s+(?:antibiotic|medication|drug|painkiller)s?\s+(?:should|to|for)\b")),
]


def _normalise(text: str) -> str:
    stripped = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9.]+", " ", stripped.lower()).strip()


def keyword_hits(text: str | None) -> list[str]:
    if not text:
        return []
    return sorted({m.group(0).lower() for p in _KEYWORD_PATTERNS for m in p.finditer(text)})


def rule_hits(text: str | None) -> list[str]:
    if not text:
        return []
    norm = _normalise(text)
    return sorted({name for name, pattern in _RULES if pattern.search(norm)})


def find_clinical_intent(text: str | None) -> list[str]:
    """Union of both layers. Kept under the original name so existing callers keep working."""
    return sorted(set(keyword_hits(text)) | set(rule_hits(text)))


def enforce_operational_scope(text: str | None) -> None:
    hits = find_clinical_intent(text)
    if hits:
        raise AppError(
            422,
            "CLINICAL_SCOPE_REFUSED",
            "Out of scope",
            "This platform supports operational coordination only. It does not provide diagnosis, "
            "triage priority or treatment recommendations. Clinician authority remains outside the system.",
        )
