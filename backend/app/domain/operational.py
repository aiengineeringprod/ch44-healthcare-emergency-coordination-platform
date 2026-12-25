"""Plain, ORM-free operational snapshot consumed by the agents. Agents are pure functions over this data,
which keeps them unit-testable without a database."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class BedRecord:
    code: str
    department_code: str
    bed_class: str
    status: str
    source: str
    observed_at: datetime


@dataclass(frozen=True)
class StaffRecord:
    department_code: str
    role: str
    on_shift: int
    required: int
    source: str
    observed_at: datetime


@dataclass(frozen=True)
class ResourceRecord:
    kind: str
    code: str
    status: str
    source: str
    observed_at: datetime


@dataclass(frozen=True)
class QueueRecord:
    modality: str
    queue_length: int
    avg_wait_minutes: int
    source: str
    observed_at: datetime


@dataclass(frozen=True)
class EventRecord:
    event_type: str
    event_time: datetime
    source: str


@dataclass(frozen=True)
class EncounterRecord:
    ref: str
    department_code: str
    bed_class: str
    flow_status: str
    wait_minutes: int
    observed_at: datetime


@dataclass
class OperationalData:
    as_of: datetime
    beds: list[BedRecord] = field(default_factory=list)
    staff: list[StaffRecord] = field(default_factory=list)
    resources: list[ResourceRecord] = field(default_factory=list)
    queues: list[QueueRecord] = field(default_factory=list)
    events: list[EventRecord] = field(default_factory=list)
    encounters: list[EncounterRecord] = field(default_factory=list)
    stale_after_minutes: int = 30

    def freshness_minutes(self, observed_at: datetime) -> float:
        return max(0.0, (self.as_of - observed_at).total_seconds() / 60.0)

    def is_stale(self, observed_at: datetime) -> bool:
        return self.freshness_minutes(observed_at) > self.stale_after_minutes
