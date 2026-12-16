"""What the services may know of the chat's session: how a turn ends, what a turn hands the session, and the agent that runs it
somewhere. Where and how the session runs stays in chat/."""

from __future__ import annotations

from typing import Literal

from harness_control_plane.models import FrozenModel

ChatStatus = Literal["answered", "stopped", "failed"]


class ChatOutcome(FrozenModel):
    """How the session ended a turn: its answer, or the sentence that says why there is none."""

    status: ChatStatus
    text: str = ""
    reason: str = ""
