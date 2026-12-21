"""What the owner API tells the browser about a login, a preview and the record a reply binds to. No word in them is there
only to be shown; every sentence is the screen's."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from harness_control_plane.api.replies import WaitingReason
from harness_control_plane.models import FrozenModel
from harness_control_plane.services.chat_port import ChatStatus, Conversation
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


class ChatOffReply(FrozenModel):
    """The chat is off: the line that turns it on and the file it goes in; nothing else was read."""

    chat: Literal["off"]
    turn_on: str = Field(description='The exact line to add to the settings file: "chat": "on".')
    settings_file: str = Field(description="The resolved path of the settings file harness web reads.")


class ChatOnReply(FrozenModel):
    chat: Literal["on"]
    record_id: str | None = Field(description="The record the read is for; null on the bare read, which the panel makes before one is bound.")
    worker: Literal["alive", "missing"] = Field(description="Whether the chat worker harness web starts beat its heartbeat in the last 15 seconds.")
    conversation: Conversation | None = Field(description="The record's newest conversation as memory's HEAD holds it; null when it has none.")


ChatReadReply = Annotated[ChatOnReply | ChatOffReply, Field(discriminator="chat")]


class ChatTurnReply(FrozenModel):
    """A turn memory now holds: its id, how the session ended it, the commit that wrote it, and the conversation as it stands after."""

    turn_id: str
    status: ChatStatus
    reason: str | None = Field(description="The session's sentence when it stopped or failed the turn; null when it answered.")
    commit: str | None = Field(description="The memory commit that wrote the turn; null when a retry found it already written.")
    conversation: Conversation | None = Field(description="The record's newest conversation as memory's HEAD holds it after the write.")
