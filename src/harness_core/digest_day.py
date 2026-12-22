"""The shape of one digest day, as the CLI prints it and the Control Plane reads it.

It is apart from harness.py because it needs pydantic, and the CLI starts without it.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field

# The link travels to a page, so only a whole pull request address passes. Keep pydantic's default regex
# engine: there `$` refuses a trailing newline, which Python's `re` would let through.
PULL_REQUEST_URL_PATTERN = r"^https://github\.com/[\w.-]+/[\w.-]+/pull/[0-9]+$"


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
