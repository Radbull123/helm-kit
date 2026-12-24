"""What a record write is made of: the values each closed field takes, the shape of a record kind's schema, the commit that carries a write,
and the control plane's channel, which every record and commit of one owner call is marked with."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal

from pydantic import BaseModel, ConfigDict

from harness_core.memory.commit_message import CHANNEL_TRAILER_KEY, PANE_CHANNEL, REC_TAG_TRAILER_KEY, compose_commit_message, job_trailer
from harness_core.memory.models import FileChange
from harness_core.models import FrozenModel
from harness_core.text import one_line

# Literals, not enums: a value is compared, stored and printed as the plain text a file holds, and get_args is the tuple a refusal prints.
Provenance = Literal["user-confirmed", "observed", "hypothesis"]
DEFAULT_PROVENANCE: Provenance = "observed"
Scope = Literal["module", "cross-module", "global"]
Category = Literal["domain", "architecture", "api-contract", "data", "security", "money", "process", "product", "priority", "risk-accepted"]
Desk = Literal["owner", "architecture", "product"]
Priority = Literal["P0", "P1", "P2", "P3"]
QuestionKind = Literal["info", "decision", "authorization"]
QuestionDestination = Literal["architecture", "product"]
QuestionStatus = Literal["open", "partial", "answered"]
OPEN_QUESTION_STATUSES: tuple[QuestionStatus, ...] = ("open", "partial")
DecisionStatus = Literal["pending-review", "active", "superseded", "revoked"]
LIVE_DECISION_STATUSES: tuple[DecisionStatus, ...] = ("pending-review", "active")
EscalationStatus = Literal["open", "closed"]
OPEN_ESCALATION_STATUS: EscalationStatus = "open"
ActionStatus = Literal["requested", "succeeded", "failed", "uncertain"]
SETTLED_ACTION_STATUSES: tuple[ActionStatus, ...] = ("succeeded", "failed")
NEW_FEATURE_STATUS = "pending"
EvidenceResult = Literal["pass", "fail", "inconclusive"]
CorrectionChange = Literal["superseded", "revoked"]
HELD_STATUS = "held"
PANE_RECORDER = "control-pane"
AUTHORIZATION_KIND: QuestionKind = "authorization"
OWNER_ONLY_TAG = "owner-only"
TASTE_TAG = "taste"
LEAD_ANSWER_FIELD = "lead_answer"
HELD_UNTIL_FIELD = "held_until"


class RecordSchema(FrozenModel):
    """The §6 fields a record kind carries after the §5 envelope, and the values each closed field allows."""

    fields: tuple[str, ...]
    allowed: dict[str, tuple[str, ...]] = {}
    has_id: bool = True


class OwnerChannel(FrozenModel):
    """While set, every record says `recorded_by: control-pane` and every commit carries the channel and tag trailers."""

    rec_tag: str

    def trailers(self) -> list[str]:
        return [f"{CHANNEL_TRAILER_KEY}: {PANE_CHANNEL}", f"{REC_TAG_TRAILER_KEY}: {self.rec_tag}"]


OWNER_CHANNEL: ContextVar[OwnerChannel | None] = ContextVar("owner_channel", default=None)


def owner_channel_trailers() -> list[str]:
    channel = OWNER_CHANNEL.get()
    return channel.trailers() if channel else []


@contextmanager
def owner_channel(channel: OwnerChannel) -> Iterator[None]:
    token = OWNER_CHANNEL.set(channel)
    try:
        yield
    finally:
        OWNER_CHANNEL.reset(token)


class CommitDetails(BaseModel):
    """What the commit message says about one record write; the write may still add to it before it is committed."""

    model_config = ConfigDict(extra="forbid", strict=True)

    owner: str
    record_label: str
    summary: str
    record_path: str
    modules: list[str]
    author: str
    attribution: str
    reason: str
    scope: str | None = None
    source: str | None = None
    reworded_from: str | None = None
    meeting: str | None = None
    extra_trailers: list[str] = []

    def message(self) -> str:
        trailers = [
            f"Record: {self.record_path}",
            f"Module: {', '.join(self.modules)}",
            f"Scope: {self.scope}" if self.scope else None,
            f"By: {self.author} ({self.attribution})" if self.attribution else f"By: {self.author}",
            f"Source: {self.source}" if self.source else None,
            f"Meeting: {self.meeting}" if self.meeting else None,
            *self.extra_trailers,
            *owner_channel_trailers(),
            f"Reworded-from: {one_line(self.reworded_from)}" if self.reworded_from else None,
            job_trailer(),
        ]
        return compose_commit_message(self.owner, self.record_label, self.summary, self.reason, trailers)


class RecordWrite(BaseModel):
    """Every file one record write touches, committed together. A verdict or a click adds its own files to a decision's."""

    model_config = ConfigDict(extra="forbid", strict=True)

    record_id: str
    changes: list[FileChange]
    commit: CommitDetails
    printed: str


class LabelledOption(FrozenModel):
    """A choice's option letter, when it starts with one, and its own words."""

    letter: str | None
    words: str


class IndexRow(FrozenModel):
    """A topic file's row in a domain INDEX table, split on its pipes."""

    line_number: int
    cells: list[str]
