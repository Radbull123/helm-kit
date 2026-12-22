"""The shapes of the daily digest: the day view the CLI prints and the Control Plane reads."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from harness_core.harness import ISO_DATE_LENGTH


class Status(StrEnum):
    """The status words the rules compare: a feature's, a pending decision's and a successful action's. `new` stands for a
    feature the window's start did not hold."""

    NEW = "new"
    PENDING = "pending"
    BLOCKED = "blocked"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    PENDING_REVIEW = "pending-review"
    SUCCEEDED = "succeeded"


# The link travels to a page, so only a whole pull request address passes. Keep pydantic's default regex
# engine: there `$` refuses a trailing newline, which Python's `re` would let through.
PULL_REQUEST_URL = r"https://github\.com/[\w.-]+/[\w.-]+/pull/(?P<number>[0-9]+)"
PULL_REQUEST_URL_PATTERN = rf"^{PULL_REQUEST_URL}$"


class _ContractShape(BaseModel):
    """No field has a default, so each is always present; one that may be empty says `| None`."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class DigestCounts(_ContractShape):
    waits: int
    decisions: int
    open_escalations: int
    merges: int


class DigestWaitingDecision(_ContractShape):
    id: str
    title: str | None
    line: str
    question: str | None
    precedents: list[str]
    marker: str | None


class DigestDecision(_ContractShape):
    id: str
    line: str


class DigestMerge(_ContractShape):
    number: int
    url: str = Field(pattern=PULL_REQUEST_URL_PATTERN)


class DigestMove(_ContractShape):
    id: str
    title: str
    from_status: str
    to_status: str
    merges: list[DigestMerge]
    next: str | None


class DigestMoves(_ContractShape):
    done: list[DigestMove]
    started: list[DigestMove]
    new_and_retired: list[DigestMove]


class DigestLeadNext(_ContractShape):
    lead: str
    feature: str | None
    title: str | None


class DigestChannelCount(_ContractShape):
    channel: str
    count: int


class DigestWriteCheck(_ContractShape):
    channels: list[DigestChannelCount]
    flagged: list[str]


class DigestOwnerRecord(_ContractShape):
    id: str
    kind: str
    channel: str
    words: str
    commit: str


class DayView(_ContractShape):
    day: date
    since: date
    title: str
    summary: str | None
    counts: DigestCounts
    waiting: list[DigestWaitingDecision]
    decisions: list[DigestDecision]
    moves: DigestMoves
    next: list[DigestLeadNext]
    write_check: DigestWriteCheck
    details: list[DigestOwnerRecord]


class DigestDayWaits(_ContractShape):
    day: date
    waits: int


class Window(_ContractShape):
    """The whole UTC days a view covers, `since` and `day` included. Records are stamped in UTC, so their days compare as text."""

    since: date
    day: date

    def holds(self, recorded_at: str) -> bool:
        return self.since.isoformat() <= recorded_at[:ISO_DATE_LENGTH] <= self.day.isoformat()

    def recorded_by_its_end(self, recorded_at: str) -> bool:
        return recorded_at[:ISO_DATE_LENGTH] <= self.day.isoformat()


class RoadmapFeature(_ContractShape):
    """A feature as roadmap.json held it at one commit, with the module whose evidence counts for it."""

    module: str
    entry: dict[str, Any]


class Past(_ContractShape):
    """The memory at a window's two ends: each feature before the window and at its end, and the decisions whose status changed."""

    before: dict[str, RoadmapFeature]
    after: dict[str, RoadmapFeature]
    restatused: frozenset[str]


class MergedPull(_ContractShape):
    """One pull request merged in the window, and the features its records name."""

    merge: DigestMerge
    feature_ids: frozenset[str]
