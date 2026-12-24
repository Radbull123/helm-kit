"""One record's chat under the pane's promises: open only between the owner's Start and Finish, only for a question, escalation or
decision, each turn handed to the session and written into memory by `harness owner converse` alone, and every turn it takes,
admitted or refused, one attempts line (a record it does not take is a 404 and leaves none)."""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from collections.abc import Callable

from harness_control_plane.api.owner_replies import ChatReadReply, ChatTurnReply
from harness_control_plane.chat.transcript import (BLOCK_LIMIT_BYTES, CONVERSATION_LIMIT_BYTES, TurnRecord, newest_conversation,
                                                  render_block, title_of, turn_input)
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.attempts import AttemptLog, utc_text
from harness_control_plane.owner.forms import ChatForm
from harness_control_plane.owner.refusal import HTTP_CONFLICT, HTTP_UNAVAILABLE, REFUSED_PREFIX, OwnerRefused, Refusal
from harness_control_plane.owner.sessions import OwnerSession
from harness_control_plane.services.chat_port import ChatAgent, ChatOutcome, Conversation, TurnInput
from harness_control_plane.services.memory_port import Kind, MemoryReader, Record
from harness_control_plane.services.owner_actions import REASON_LIMIT
from harness_control_plane.services.owner_port import CliResult, ConverseCall, OwnerRunner
from harness_control_plane.settings import WebSettings

CHAT_KINDS: frozenset[Kind] = frozenset({"question", "escalation", "decision"})
CHAT_KIND = "chat"
CANCELLED_RESULT = "stopped"
NOT_OPEN = Refusal(status_code=HTTP_CONFLICT, reason="chat not open", detail="the chat is not open; press Start to open one")
# What the record says of a turn the owner ended; the worker words its own stop.
ENDED_BY_FINISH = "Finish was pressed before the session answered; this question has no answer"
ENDED_BY_LOCK = "the Control Plane was locked before the session answered; this question has no answer"
CONVERSATION_FULL = Refusal(status_code=HTTP_CONFLICT, reason="conversation full",
                            detail="this conversation is full; press Finish, then Start to open a new one")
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


class OpenChat(FrozenModel):
    """The chat between a Start and its Finish. Only the API's own process holds it, so no restart leaves one open."""

    record_id: str
    login: OwnerSession
    worker: str
    earlier: str | None  # the record's newest conversation at Start; a newer one is this chat's own


class ChatService:
    def __init__(self, agent: ChatAgent, runner: OwnerRunner, reader: MemoryReader, log: AttemptLog, settings: WebSettings,
                 clock: Callable[[], float]) -> None:
        self.agent = agent
        self.runner = runner
        self.reader = reader
        self.log = log
        self.settings = settings
        self.clock = clock
        self.opened: OpenChat | None = None
        self.turns = asyncio.Lock()  # one turn at a time, from its session to the end of its memory write
        self.turn_limit: asyncio.Timeout | None = None  # around the running session; Finish and Lock make it due
        self.ended_by = ENDED_BY_FINISH

    async def chat_record(self, record_id: str) -> Record | None:
        found = (await self.reader.current()).records.get(record_id)
        return found if found is not None and found.kind in CHAT_KINDS else None

    async def newest(self, record_id: str) -> Conversation | None:
        return await asyncio.to_thread(newest_conversation, self.settings.memory_root, record_id, self.settings.git_timeout_seconds)

    def open_chat(self, login: OwnerSession, worker: str | None) -> OpenChat | None:
        """Open for the login that started it alone, and while the worker it started with runs: another login or a new worker is a Finish."""
        chat = self.opened
        return chat if chat is not None and (chat.login, chat.worker) == (login, worker) else None

    async def shown(self, record_id: str | None, login: OwnerSession) -> ChatReadReply | None:
        """The open chat, whatever record is asked for, else that record's newest conversation; None for a record the chat does not take."""
        worker = await self.agent.worker()
        chat = self.open_chat(login, worker)
        if chat is None and record_id is not None and await self.chat_record(record_id) is None:
            return None
        about = record_id if chat is None else chat.record_id
        conversation = None if about is None else await self.newest(about)
        if chat is not None and conversation is not None and conversation.path == chat.earlier:
            conversation = None
        return ChatReadReply(open=chat is not None, record_id=about, worker="missing" if worker is None else "alive", conversation=conversation)

    async def start(self, route: str, record_id: str, login: OwnerSession) -> ChatReadReply | None:
        """A chat already open stays as it is, so a second click or tab changes nothing."""
        if await self.chat_record(record_id) is None:
            return None
        if self.open_chat(login, await self.agent.worker()) is not None:
            return await self.shown(record_id, login)
        async with self.turns:  # the last chat's turn is in memory before the newest conversation is read
            worker = await self.agent.worker()
            if worker is None:
                raise await self.refused(route, record_id, NO_WORKER)
            if self.open_chat(login, worker) is None:
                earlier = await self.newest(record_id)
                self.opened = OpenChat(record_id=record_id, login=login, worker=worker, earlier=None if earlier is None else earlier.path)
                await self.log.record(route, "started", kind=CHAT_KIND, id=record_id)
        return await self.shown(record_id, login)

    def close(self, ended_by: str) -> None:
        """Nothing is awaited: the chat takes no turn from here on, and a running session is told to stop."""
        self.opened = None
        if self.turn_limit is not None:
            self.turn_limit.reschedule(asyncio.get_running_loop().time())
            self.turn_limit, self.ended_by = None, ended_by

    async def finish(self, route: str, record_id: str, login: OwnerSession) -> ChatReadReply | None:
        if self.opened is not None and self.opened.record_id == record_id:
            self.close(ENDED_BY_FINISH)
            await self.log.record(route, "finished", kind=CHAT_KIND, id=record_id)
        async with self.turns:  # the ended turn is in memory before the conversation is shown
            return await self.shown(record_id, login)

    async def until_ended(self, turn: TurnInput) -> ChatOutcome:
        """The session's ending, or, when Finish or Lock comes first, the turn ended there: leaving the agent's call is what stops its session."""
        try:
            async with asyncio.timeout(None) as self.turn_limit:
                return await self.agent.run(turn)
        except TimeoutError:
            return ChatOutcome(status="stopped", reason=self.ended_by)
        finally:
            self.turn_limit = None

    async def refused(self, route: str, record_id: str, refusal: Refusal) -> OwnerRefused:
        """A refusal past the gate leaves its attempts line too, so the log holds every turn the owner asked for."""
        await self.log.record(route, REFUSED_PREFIX + refusal.reason, kind=CHAT_KIND, id=record_id)
        return OwnerRefused(refusal)

    async def turn(self, route: str, record_id: str, form: ChatForm, login: OwnerSession) -> ChatTurnReply | TurnNotKept | TurnMayBeWritten | None:
        """None for a record the chat does not take; a refusal raises, its attempts line written."""
        record = await self.chat_record(record_id)
        if record is None:
            return None
        worker = await self.agent.worker()
        if worker is None:
            raise await self.refused(route, record.id, NO_WORKER)
        chat = self.open_chat(login, worker)
        if chat is None or chat.record_id != record.id:
            raise await self.refused(route, record.id, NOT_OPEN)
        if self.turns.locked():
            raise await self.refused(route, record.id, TURN_RUNNING)
        async with self.turns:  # a free lock is taken without a wait, so two turns cannot both pass
            return await self.admitted(route, record, form, chat)

    async def written(self, call: ConverseCall, block: bytes) -> CliResult:
        """Every attempt carries the same turn id and block, so the CLI writes the turn once, however many attempts reach it.
        A not-written refusal that follows an unsettled attempt proves nothing about it, so the first unsettled result is the answer."""
        unsettled: CliResult | None = None
        result = await self.runner.run(call, dry_run=False, body=block)
        for pause in RETRY_PAUSES_SECONDS:
            if result.status == "written" or asyncio.current_task().cancelling():  # a forced stop waits for one attempt, never for a retry
                return result
            if unsettled is None and left_unsettled(result):
                unsettled = result
            await asyncio.sleep(pause)
            result = await self.runner.run(call, dry_run=False, body=block)
        if result.status == "written" or unsettled is None:
            return result
        return unsettled

    async def admitted(self, route: str, record: Record, form: ChatForm, chat: OpenChat) -> ChatTurnReply | TurnNotKept | TurnMayBeWritten:
        conversation = await self.newest(record.id)
        new = conversation is None or conversation.path == chat.earlier
        if not new and conversation.size_bytes + BLOCK_LIMIT_BYTES > CONVERSATION_LIMIT_BYTES:
            raise await self.refused(route, record.id, CONVERSATION_FULL)
        if self.opened is not chat:  # Finish came while the conversation was read
            raise await self.refused(route, record.id, NOT_OPEN)
        try:
            turn_id = uuid.uuid4().hex
            asked_at = utc_text(self.clock())
            outcome = await self.until_ended(turn_input(turn_id, record, "" if new else conversation.text, form.text))
            block = render_block(TurnRecord(turn_id=turn_id, owner_text=form.text, asked_at=asked_at, ended_at=utc_text(self.clock()),
                                            outcome=outcome))
            call = ConverseCall(record_id=record.id, turn_id=turn_id, body_sha256=hashlib.sha256(block).hexdigest(), new=new,
                                title=title_of(form.text) if new else "")
            result = await self.written(call, block)
        except asyncio.CancelledError:
            # the API is being stopped by force: the agent has deleted its turn file, and the turn still gets its one line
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
