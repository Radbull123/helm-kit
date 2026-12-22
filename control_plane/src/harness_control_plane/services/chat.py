"""One record's chat under the pane's promises: off until the project's owner turns it on, only for a question, escalation or
decision, each turn handed to the session and written into memory by `harness owner converse` alone, and every turn it takes,
admitted or refused, one attempts line (a record it does not take is a 404 and leaves none)."""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from collections.abc import Callable

from harness_control_plane.api.owner_replies import ChatOffReply, ChatOnReply, ChatTurnReply
from harness_control_plane.chat.transcript import (BLOCK_LIMIT_BYTES, CONVERSATION_LIMIT_BYTES, TurnRecord, newest_conversation,
                                                  render_block, title_of, turn_input)
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.attempts import AttemptLog, utc_text
from harness_control_plane.owner.forms import ChatForm
from harness_control_plane.owner.refusal import HTTP_BAD_REQUEST, HTTP_CONFLICT, HTTP_UNAVAILABLE, REFUSED_PREFIX, OwnerRefused, Refusal
from harness_control_plane.services.chat_port import ChatAgent, Conversation
from harness_control_plane.services.memory_port import Kind, MemoryReader, Record
from harness_control_plane.services.owner_actions import REASON_LIMIT
from harness_control_plane.services.owner_port import CliResult, ConverseCall, OwnerRunner
from harness_control_plane.settings import CHAT_OFF_SENTENCE, CHAT_ON, CHAT_ON_LINE, WebSettings, chat_switch_file, chat_switch_in

CHAT_KINDS: frozenset[Kind] = frozenset({"question", "escalation", "decision"})
CHAT_KIND = "chat"
CANCELLED_RESULT = "stopped"
NEW_NEEDED = Refusal(status_code=HTTP_BAD_REQUEST, reason="form")  # a turn without `new` needs a conversation in HEAD to go on with
CONVERSATION_FULL = Refusal(status_code=HTTP_CONFLICT, reason="conversation full",
                            detail="this conversation is full; start a new conversation on this record")
TURN_RUNNING = Refusal(status_code=HTTP_CONFLICT, reason="turn running",
                       detail="another turn of this chat is still running; send this one when its answer is in")
NO_WORKER = Refusal(status_code=HTTP_UNAVAILABLE, reason="chat worker",
                    detail="the chat worker is not running; stop the Control Plane and start it again with harness web")
RETRY_PAUSES_SECONDS = (1.0, 2.0)  # one pause per retry, so a write is tried at most 3 times
NOT_KEPT_SENTENCE = "not written: {reason}; nothing was kept, send it again"
# From the CLI's commit_stopped_text (src/harness_core/harness.py), the one refusal after which the turn may have landed.
# A test builds the sentence from that function, so a rewording turns it red.
MAY_BE_WRITTEN_MARK = "so the turn may be written"
MAY_BE_WRITTEN_SENTENCE = "this turn may have been written: {reason}; open this record's page to see what memory holds before you send it again"


class TurnNotKept(FrozenModel):
    """A turn memory does not hold: the sentence that says why, and the session's part, which the panel shows as not kept."""

    sentence: str
    reply: str


class TurnMayBeWritten(FrozenModel):
    """A turn an attempt left unsettled and no later attempt wrote: memory may or may not hold it, so only the page, read from HEAD, can say."""

    sentence: str


def refused_without_writing(result: CliResult) -> bool:
    """A refusal after which nothing of the turn is in memory; the one that says the turn may be written is not."""
    return result.status == "refused" and MAY_BE_WRITTEN_MARK not in result.reason


def left_unsettled(result: CliResult) -> bool:
    """Not written, and not a refusal that proves nothing landed: memory may or may not hold the turn."""
    return result.status != "written" and not refused_without_writing(result)


class ChatService:
    def __init__(self, agent: ChatAgent, runner: OwnerRunner, reader: MemoryReader, log: AttemptLog, settings: WebSettings,
                 clock: Callable[[], float]) -> None:
        self.agent = agent
        self.runner = runner
        self.reader = reader
        self.log = log
        self.settings = settings
        self.clock = clock
        self.busy = False

    def settings_file(self) -> str:
        """The file the switch lives in, resolved, as the owner opens it to add the line; the worker reads the same one."""
        return str(chat_switch_file(self.settings.project.state_dir).expanduser().resolve())

    async def chat_is_on(self) -> bool:
        """Read on each request, off the event loop, with the worker's own reader."""
        return await asyncio.to_thread(chat_switch_in, chat_switch_file(self.settings.project.state_dir)) == CHAT_ON

    async def chat_record(self, record_id: str) -> Record | None:
        found = (await self.reader.current()).records.get(record_id)
        return found if found is not None and found.kind in CHAT_KINDS else None

    async def newest(self, record_id: str) -> Conversation | None:
        return await asyncio.to_thread(newest_conversation, self.settings.memory_root, record_id, self.settings.git_timeout_seconds)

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
        return reply.model_copy(update={"record_id": record_id, "conversation": await self.newest(record_id)})

    def off_refusal(self) -> Refusal:
        return Refusal(status_code=HTTP_CONFLICT, reason="chat off", detail=CHAT_OFF_SENTENCE.format(settings_file=self.settings_file()))

    async def refused(self, route: str, record_id: str, refusal: Refusal) -> OwnerRefused:
        """A refusal past the gate leaves its attempts line too, so the log holds every turn the owner asked for."""
        await self.log.record(route, REFUSED_PREFIX + refusal.reason, kind=CHAT_KIND, id=record_id)
        return OwnerRefused(refusal)

    async def turn(self, route: str, record_id: str, form: ChatForm) -> ChatTurnReply | TurnNotKept | TurnMayBeWritten | None:
        """None for a record the chat does not take; a refusal raises, its attempts line written."""
        if not await self.chat_is_on():
            raise await self.refused(route, record_id, self.off_refusal())
        record = await self.chat_record(record_id)
        if record is None:
            return None
        if self.busy:
            raise await self.refused(route, record.id, TURN_RUNNING)
        self.busy = True  # no await between the check and the set, so two turns cannot both pass
        try:
            return await self.admitted(route, record, form)
        finally:
            self.busy = False

    async def written(self, call: ConverseCall, block: bytes) -> CliResult:
        """Every attempt carries the same turn id and block, so the CLI writes the turn once, however many attempts reach it.
        A not-written refusal that follows an unsettled attempt proves nothing about it, so the first unsettled result is the answer."""
        unsettled: CliResult | None = None
        result = await self.runner.run(call, dry_run=False, body=block)
        for pause in RETRY_PAUSES_SECONDS:
            if result.status == "written":
                return result
            if unsettled is None and left_unsettled(result):
                unsettled = result
            await asyncio.sleep(pause)
            result = await self.runner.run(call, dry_run=False, body=block)
        if result.status == "written" or unsettled is None:
            return result
        return unsettled

    async def admitted(self, route: str, record: Record, form: ChatForm) -> ChatTurnReply | TurnNotKept | TurnMayBeWritten:
        conversation = await self.newest(record.id)
        if not form.new and conversation is None:
            raise await self.refused(route, record.id, NEW_NEEDED)
        if not form.new and conversation is not None and conversation.size_bytes + BLOCK_LIMIT_BYTES > CONVERSATION_LIMIT_BYTES:
            raise await self.refused(route, record.id, CONVERSATION_FULL)
        earlier = "" if form.new or conversation is None else conversation.text
        if not await self.agent.alive():
            raise await self.refused(route, record.id, NO_WORKER)
        try:
            turn_id = uuid.uuid4().hex
            asked_at = utc_text(self.clock())
            outcome = await self.agent.run(turn_input(turn_id, record, earlier, form.text))
            block = render_block(TurnRecord(turn_id=turn_id, owner_text=form.text, asked_at=asked_at, ended_at=utc_text(self.clock()),
                                            outcome=outcome))
            call = ConverseCall(record_id=record.id, turn_id=turn_id, body_sha256=hashlib.sha256(block).hexdigest(), new=form.new,
                                title=title_of(form.text) if form.new else "")
            result = await self.written(call, block)
        except asyncio.CancelledError:
            # the request was dropped or the API is stopping: the agent has deleted its turn file, and the turn still gets its one line
            await self.log.record(route, CANCELLED_RESULT, kind=CHAT_KIND, id=record.id)
            raise
        if refused_without_writing(result):
            await self.log.record(route, f"not written: {result.reason[:REASON_LIMIT]}", kind=CHAT_KIND, id=record.id)
            return TurnNotKept(sentence=NOT_KEPT_SENTENCE.format(reason=result.reason), reply=outcome.text or outcome.reason)
        if result.status != "written":
            await self.log.record(route, f"may be written: {result.reason[:REASON_LIMIT]}", kind=CHAT_KIND, id=record.id)
            return TurnMayBeWritten(sentence=MAY_BE_WRITTEN_SENTENCE.format(reason=result.reason))
        await self.log.record(route, f"{result.status}: {outcome.status}", kind=CHAT_KIND, id=record.id, commits=result.commits)
        return ChatTurnReply(turn_id=turn_id, status=outcome.status, reason=outcome.reason or None,
                             commit=result.commits[-1] if result.commits else None, conversation=await self.newest(record.id))
