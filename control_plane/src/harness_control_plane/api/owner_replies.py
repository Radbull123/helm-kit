"""What the owner API tells the browser about a login, a preview and the record a reply binds to. No word in them is there
only to be shown; every sentence is the screen's."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from harness_control_plane.api.replies import WaitingReason
from harness_control_plane.models import FrozenModel
from harness_control_plane.services.memory_port import Kind
from harness_control_plane.services.owner_port import CliResult

OwnerState = Literal["locked", "unlocked"]
OpenQuestion = Literal["open-question"]
# The waiting rule's reasons, then an open question it does not list; kept as two literals so the API document stays as it was.
ReplyType = WaitingReason | OpenQuestion
OPEN_QUESTION: OpenQuestion = "open-question"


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
