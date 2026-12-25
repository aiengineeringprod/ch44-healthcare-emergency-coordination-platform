from app.core.policy import BuiltinPolicyEngine
from app.core.security import Principal, scopes_for_role

engine = BuiltinPolicyEngine()


def p(role: str, subject: str = "user-x") -> Principal:
    return Principal(subject=subject, tenant_id="t", role=role, scopes=scopes_for_role(role))


def test_bed_allocation_needs_bed_manager_or_commander():
    assert engine.can_decide_approval(p("bed_manager", "b"), "allocate_bed", "req").allowed
    assert engine.can_decide_approval(p("incident_commander", "c"), "allocate_bed", "req").allowed
    assert not engine.can_decide_approval(p("ed_coordinator", "e"), "allocate_bed", "req").allowed


def test_transfer_requires_clinician_approver_only():
    assert engine.can_decide_approval(p("clinician_approver", "c"), "submit_transfer", "req").allowed
    assert not engine.can_decide_approval(p("incident_commander", "c"), "submit_transfer", "req").allowed
    assert not engine.can_decide_approval(p("bed_manager", "b"), "submit_transfer", "req").allowed


def test_requester_cannot_approve_own_action():
    decision = engine.can_decide_approval(p("incident_commander", "same"), "reassign_staff", "same")
    assert not decision.allowed and "separation of duties" in decision.reason


def test_unknown_action_type_is_denied():
    assert not engine.can_decide_approval(p("incident_commander", "c"), "delete_everything", "req").allowed


def test_viewer_roles_cannot_decide_or_execute():
    assert not engine.can_decide_approval(p("governance_auditor", "g"), "allocate_bed", "req").allowed
    assert not engine.can_execute(p("governance_auditor", "g"), "g").allowed


def test_execution_is_bound_to_requester():
    assert engine.can_execute(p("ed_coordinator", "u1"), "u1").allowed
    assert not engine.can_execute(p("ed_coordinator", "u2"), "u1").allowed
