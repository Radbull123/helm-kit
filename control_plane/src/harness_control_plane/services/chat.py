"""One record's chat under the pane's promises: off until the project's owner turns it on, only for a question, escalation or
decision, each turn handed to the session and written into memory by `harness owner converse` alone, and every turn it admits or
refuses one attempts line."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from harness_control_plane.api.owner_replies import ChatOffReply, ChatOnReply
from harness_control_plane.owner.attempts import AttemptLog
from harness_control_plane.services.chat_port import ChatAgent
from harness_control_plane.services.memory_port import Kind, MemoryReader, Record
from harness_control_plane.services.owner_port import OwnerRunner
from harness_control_plane.settings import CHAT_ON, CHAT_ON_LINE, WebSettings, chat_switch_file, chat_switch_in

CHAT_KINDS: frozenset[Kind] = frozenset({"question", "escalation", "decision"})


class ChatService:
    def __init__(self, agent: ChatAgent, runner: OwnerRunner, reader: MemoryReader, log: AttemptLog, settings: WebSettings,
                 clock: Callable[[], float]) -> None:
        self.agent = agent
        self.runner = runner
        self.reader = reader
        self.log = log
        self.settings = settings
        self.clock = clock

    def settings_file(self) -> str:
        """The file the switch lives in, resolved, as the owner opens it to add the line; the worker reads the same one."""
        return str(chat_switch_file(self.settings.project.state_dir).expanduser().resolve())

    async def chat_is_on(self) -> bool:
        """Read on each request, off the event loop, with the worker's own reader."""
        return await asyncio.to_thread(chat_switch_in, chat_switch_file(self.settings.project.state_dir)) == CHAT_ON

    async def chat_record(self, record_id: str) -> Record | None:
        found = (await self.reader.current()).records.get(record_id)
        return found if found is not None and found.kind in CHAT_KINDS else None

    async def switch(self) -> ChatOnReply | ChatOffReply:
        """While the chat is off, how to turn it on, and nothing else read; while it is on, the worker's state, with no record bound."""
        if not await self.chat_is_on():
            return ChatOffReply(chat="off", turn_on=CHAT_ON_LINE, settings_file=self.settings_file())
        return ChatOnReply(chat="on", record_id=None, worker="alive" if await self.agent.alive() else "missing", conversation=None)

    async def conversation(self, record_id: str) -> ChatOnReply | ChatOffReply | None:
        """The switch's reply for this record; None for a record the chat does not take."""
        reply = await self.switch()
        if reply.chat == "off":
            return reply
        if await self.chat_record(record_id) is None:
            return None
        return reply.model_copy(update={"record_id": record_id})
