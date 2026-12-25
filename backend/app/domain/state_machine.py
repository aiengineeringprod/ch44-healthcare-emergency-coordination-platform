"""Explicit, validated state machines for coordination runs and actions.

Invalid transitions raise InvalidTransition; the orchestrator and repositories never write raw status strings
without passing through these tables."""

from __future__ import annotations

from app.domain.schemas import ActionStatus, RunStatus


class InvalidTransition(Exception):
    def __init__(self, machine: str, src: str, dst: str):
        super().__init__(f"{machine}: illegal transition {src} -> {dst}")
        self.machine = machine
        self.src = src
        self.dst = dst


RUN_TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.CREATED: frozenset({RunStatus.RUNNING, RunStatus.CANCELLED}),
    RunStatus.RUNNING: frozenset({
        RunStatus.PAUSED, RunStatus.AWAITING_APPROVAL, RunStatus.COMPLETED,
        RunStatus.CANCELLED, RunStatus.TIMED_OUT, RunStatus.FAILED,
    }),
    RunStatus.PAUSED: frozenset({RunStatus.RUNNING, RunStatus.CANCELLED}),
    RunStatus.AWAITING_APPROVAL: frozenset({RunStatus.COMPLETED, RunStatus.CANCELLED}),
    RunStatus.COMPLETED: frozenset(),
    RunStatus.CANCELLED: frozenset(),
    RunStatus.TIMED_OUT: frozenset({RunStatus.RUNNING}),  # resume from checkpoint
    RunStatus.FAILED: frozenset(),
}

ACTION_TRANSITIONS: dict[ActionStatus, frozenset[ActionStatus]] = {
    ActionStatus.PROPOSED: frozenset({ActionStatus.APPROVED, ActionStatus.REJECTED,
                                      ActionStatus.EXPIRED, ActionStatus.CANCELLED}),
    ActionStatus.APPROVED: frozenset({ActionStatus.EXECUTING, ActionStatus.EXPIRED, ActionStatus.CANCELLED}),
    ActionStatus.EXECUTING: frozenset({ActionStatus.SUCCEEDED, ActionStatus.FAILED, ActionStatus.UNKNOWN_OUTCOME}),
    # An unknown outcome is never retried blindly; it only resolves through reconciliation.
    ActionStatus.UNKNOWN_OUTCOME: frozenset({ActionStatus.SUCCEEDED, ActionStatus.FAILED}),
    ActionStatus.SUCCEEDED: frozenset(),
    ActionStatus.FAILED: frozenset(),
    ActionStatus.REJECTED: frozenset(),
    ActionStatus.EXPIRED: frozenset(),
    ActionStatus.CANCELLED: frozenset(),
}


def ensure_run_transition(src: RunStatus | str, dst: RunStatus | str) -> RunStatus:
    s, d = RunStatus(src), RunStatus(dst)
    if d not in RUN_TRANSITIONS[s]:
        raise InvalidTransition("run", s.value, d.value)
    return d


def ensure_action_transition(src: ActionStatus | str, dst: ActionStatus | str) -> ActionStatus:
    s, d = ActionStatus(src), ActionStatus(dst)
    if d not in ACTION_TRANSITIONS[s]:
        raise InvalidTransition("action", s.value, d.value)
    return d


def is_terminal_action(status: ActionStatus | str) -> bool:
    return not ACTION_TRANSITIONS[ActionStatus(status)]
