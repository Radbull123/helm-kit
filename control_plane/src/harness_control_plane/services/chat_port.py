"""What the services may know of the chat's session: how a turn ends, what a turn hands the session, and the agent that runs it
somewhere. Where and how the session runs stays in chat/."""

from __future__ import annotations

from typing import Literal, Protocol, runtime_checkable

from pydantic import Field

from harness_control_plane.models import FrozenModel

ChatStatus = Literal["answered", "stopped", "failed"]
WORKER_DEADLINE_SECONDS = 120.0  # how long a turn may run in the session before it is stopped
DRAIN_SECONDS = 5.0  # how long a stopped session's stream is read after its interrupt
SDK_CLOSE_SECONDS = 20.0  # the Agent SDK's own bound on closing the session's CLI child
NO_ANSWER_IN_TIME = f"the session did not answer within {int(WORKER_DEADLINE_SECONDS)} seconds; send again"
TURN_ID_PATTERN = r"^[0-9a-f]{32}$"  # uuid4().hex: the queue names its files from it, so it can never name a path


class ChatOutcome(FrozenModel):
    """How the session ended a turn: its answer, or the sentence that says why there is none."""

    status: ChatStatus
    text: str = ""
    reason: str = ""


class TurnInput(FrozenModel):
    """Everything the session reads for one turn, scrubbed: it keeps no state of its own, so the conversation comes from memory each turn."""

    turn_id: str = Field(pattern=TURN_ID_PATTERN)
    record_text: str
    conversation_text: str
    owner_text: str


class ChatMessage(FrozenModel):
    """What one side said in one turn, without the file's marks."""

    author: Literal["owner", "session"]
    text: str


class Conversation(FrozenModel):
    """A record's newest conversation as memory's HEAD holds it."""

    path: str
    text: str = Field(exclude=True)  # the file as the session reads it; no reply carries it
    size_bytes: int
    messages: list[ChatMessage]


@runtime_checkable
class ChatAgent(Protocol):
    async def run(self, turn: TurnInput) -> ChatOutcome: ...

    async def worker(self) -> str | None:
        """The running worker's id, None when none runs; another start of harness web gives another id."""
        ...
