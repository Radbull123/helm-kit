"""What the owner API tells the browser about a login, a preview and the record a reply binds to, and the one place that reads
memory to say what a reply binds to. No word in them is there only to be shown; every sentence is the screen's."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from harness_control_plane.memory.graph import MemoryIndex
from harness_control_plane.memory.records import Kind
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.runner import CliResult
from harness_control_plane.screens.views import ReplyType
from harness_control_plane.screens.waiting import VERDICT_TYPES, has_recommendation, reply_item, section_text

OwnerState = Literal["locked", "unlocked"]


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


def owner_target(index: MemoryIndex, record_id: str) -> ReplyTargetReply | None:
    """The waiting item the record is shown or bound in, else an open question bound to itself, from one snapshot of memory."""
    item = reply_item(index, record_id)
    if item is None:
        return None
    bound = index.records[item.bound_id]
    return ReplyTargetReply(type=item.type, id=item.id, bound_id=item.bound_id, bound_kind=bound.kind, bound_section=item.bound_section,
                            bound_text=section_text(bound, item.bound_section), rec_tag=item.rec_tag, digest_day=item.digest_day or None,
                            recommends=has_recommendation(item), verdict=item.type in VERDICT_TYPES)
