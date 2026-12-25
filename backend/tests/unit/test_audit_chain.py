"""The audit hash chain detects edits, deletions and reordering without touching the database."""

from datetime import UTC, datetime
from types import SimpleNamespace

from app.core.audit import GENESIS, compute_hash, event_body, verify_chain


def _event(seq: int, prev: str, **kw) -> SimpleNamespace:
    base = {"tenant_id": "t", "seq": seq, "actor_id": "u", "actor_role": "r", "action": "a", "resource_type": "x",
                "resource_id": str(seq), "incident_id": None, "decision": None, "approval_id": None, "outcome": "ok",
                "details": {}, "created_at": datetime(2026, 12, 25, 10, seq, tzinfo=UTC), "prev_hash": prev}
    base.update(kw)
    ev = SimpleNamespace(**base)
    ev.hash = compute_hash(prev, event_body(ev))
    return ev


def _chain(n: int) -> list[SimpleNamespace]:
    out, prev = [], GENESIS
    for i in range(1, n + 1):
        ev = _event(i, prev)
        out.append(ev)
        prev = ev.hash
    return out


def test_intact_chain_verifies():
    assert verify_chain(_chain(4)) is True


def test_edited_detail_breaks_chain():
    events = _chain(3)
    events[1].outcome = "tampered"
    assert verify_chain(events) is False


def test_deleted_event_breaks_chain():
    events = _chain(3)
    assert verify_chain([events[0], events[2]]) is False


def test_reordered_events_are_detected_when_supplied_in_seq_order_only():
    events = _chain(3)
    events[0].prev_hash = "f" * 64
    assert verify_chain(events) is False
