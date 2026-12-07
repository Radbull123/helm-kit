"""What the owner API tells the browser about a login, a preview and the record a reply binds to, and the one place that reads
memory to say what a reply binds to. No word in them is there only to be shown; every sentence is the screen's."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from harness_control_plane.api.record_keys import is_open_question
from harness_control_plane.api.replies import WaitingReason
from harness_control_plane.api.waiting import VERDICT_REASONS, waiting_records
from harness_control_plane.memory.graph import MemoryIndex
from harness_control_plane.memory.records import Kind, Record
from harness_control_plane.memory.rectag import OWN_SECTION_OF_KIND
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.runner import CliResult

OwnerState = Literal["locked", "unlocked"]
OpenQuestion = Literal["open-question"]
# The waiting rule's reasons, then an open question it does not list; kept as two literals so the API document stays as it was.
ReplyType = WaitingReason | OpenQuestion
OPEN_QUESTION: OpenQuestion = "open-question"
DIGEST_KIND: Kind = "decision"  # the one kind a digest lists
# A section that reads only this is no text: the record screens leave it out, and so does a reply.
NONE_SECTION_TEXT = "none"
NO_RECOMMENDATION_WORDS = frozenset({"", NONE_SECTION_TEXT})


class OwnerSessionReply(FrozenModel):
    state: OwnerState
    csrf: str | None = Field(description="This login's CSRF token, which every owner POST but unlock posts back; null when locked.")
    ends_at: datetime | None = Field(description="When this login ends at the latest; null when locked.")


class PreviewReply(FrozenModel):
    result: CliResult
    confirm: str = Field(description="Lets this login write exactly this preview, once, within 10 minutes; posted back as issued.")


class ReplyTargetReply(FrozenModel):
    """What an owner reply to a record binds to; `bound_kind` and `id` let the screen link the records, and every word it shows is its own."""

    type: ReplyType
    id: str
    bound_id: str
    bound_kind: Kind
    bound_section: str
    bound_text: str = Field(description="The bound section's text, whole.")
    rec_tag: str = Field(description="The rec-tag of the bound section's raw text, rec:none when it has none; posted back as read.")
    digest_day: str | None = Field(description="The day of the open digest that lists the bound decision, or null.")
    recommends: bool
    verdict: bool


def bound_text_of(record: Record, section_name: str) -> str:
    """The first section of that name that says more than a bare `none`, whole; empty when there is none."""
    return next((section.text for section in record.sections
                 if section.name == section_name and section.text.strip().lower() != NONE_SECTION_TEXT), "")


def recommends(bound_text: str) -> bool:
    """The bound text says more than `none`, white space and full stops around it aside."""
    return bound_text.strip().strip(".").strip().lower() not in NO_RECOMMENDATION_WORDS


def target_reply(index: MemoryIndex, reply_type: ReplyType, shown: Record, bound: Record) -> ReplyTargetReply:
    section_name = OWN_SECTION_OF_KIND[bound.kind]
    bound_text = bound_text_of(bound, section_name)
    digest_day = index.open_digest_days.get(bound.id) if bound.kind == DIGEST_KIND else None
    return ReplyTargetReply(type=reply_type, id=shown.id, bound_id=bound.id, bound_kind=bound.kind, bound_section=section_name,
                            bound_text=bound_text, rec_tag=bound.own_tag, digest_day=digest_day or None,
                            recommends=recommends(bound_text), verdict=reply_type in VERDICT_REASONS)


def owner_target(index: MemoryIndex, record_id: str) -> ReplyTargetReply | None:
    """The waiting item the record is shown or bound in, else an open question bound to itself, from one snapshot of memory."""
    waiting = next((item for item in waiting_records(index) if record_id in (item.id, item.bound.id)), None)
    if waiting is not None:
        return target_reply(index, waiting.reason, waiting.record, waiting.bound)
    record = index.records.get(record_id)
    if record is not None and is_open_question(record):
        return target_reply(index, OPEN_QUESTION, record, record)
    return None
