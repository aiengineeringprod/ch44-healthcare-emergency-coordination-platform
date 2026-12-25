import pytest

from app.domain.schemas import ActionStatus, RunStatus
from app.domain.state_machine import (
    InvalidTransition,
    ensure_action_transition,
    ensure_run_transition,
    is_terminal_action,
)


def test_happy_action_path_is_allowed():
    s = ensure_action_transition(ActionStatus.PROPOSED, ActionStatus.APPROVED)
    s = ensure_action_transition(s, ActionStatus.EXECUTING)
    assert ensure_action_transition(s, ActionStatus.SUCCEEDED) == ActionStatus.SUCCEEDED


def test_unknown_outcome_cannot_be_retried_directly():
    with pytest.raises(InvalidTransition):
        ensure_action_transition(ActionStatus.UNKNOWN_OUTCOME, ActionStatus.EXECUTING)


def test_proposed_cannot_execute_without_approval():
    with pytest.raises(InvalidTransition):
        ensure_action_transition(ActionStatus.PROPOSED, ActionStatus.EXECUTING)


def test_terminal_actions_have_no_exits():
    for status in (ActionStatus.SUCCEEDED, ActionStatus.FAILED, ActionStatus.REJECTED):
        assert is_terminal_action(status)


def test_run_pause_resume_and_timeout_resume():
    assert ensure_run_transition(RunStatus.RUNNING, RunStatus.PAUSED) == RunStatus.PAUSED
    assert ensure_run_transition(RunStatus.PAUSED, RunStatus.RUNNING) == RunStatus.RUNNING
    assert ensure_run_transition(RunStatus.TIMED_OUT, RunStatus.RUNNING) == RunStatus.RUNNING


def test_completed_run_is_final():
    with pytest.raises(InvalidTransition):
        ensure_run_transition(RunStatus.COMPLETED, RunStatus.RUNNING)
