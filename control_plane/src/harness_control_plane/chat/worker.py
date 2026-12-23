"""The chat worker harness web starts beside its stack. It serves the chat's queue on the project owner's own Claude login and on
nothing else, so it refuses to start where a credential variable or an Anthropic profile would take the login's place. It starts no
session until a turn comes, and ends it when the turn is taken back or the worker is stopped."""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import signal
import sys
import time
from collections.abc import Mapping
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient
from intake.config import forbidden_credentials_present
from pydantic import ValidationError

from harness_control_plane.chat.queue import CHAT_FOLDER, HEARTBEAT_FILE, QUEUE_FOLDER, TURN_SUFFIX, reply_file, write_whole
from harness_control_plane.chat.session import CHAT_MODEL, COULD_NOT_RUN, ChatClientFactory, TurnEnding, chat_options, failed, run_turn, system_prompt
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.attempts import utc_text
from harness_control_plane.services.chat_port import WORKER_DEADLINE_SECONDS, ChatOutcome, ChatStatus, TurnInput

HEARTBEAT_SECONDS = 5
REFUSED_EXIT = 2
CREDENTIAL_REFUSED = ("the chat worker refuses to start: {name} is set; the chat runs on the Claude login only, so unset it and "
                      "start harness web again")
PROFILE_REFUSED = ("the chat worker refuses to start: {path} holds an Anthropic profile, which would outrank the chat's Claude "
                   "login; remove it or log it out with ant auth logout")
ANTHROPIC_PROFILES = Path(".config") / "anthropic"
PROFILE_FILES = ("active_config", "configs/*")
QUEUE_POLL_SECONDS = 0.25
LOG_FILE = "worker.log"
LOG_LINES_KEPT = 1000
ENTRY_FILE = "ENTRY.md"
MILLISECONDS_PER_SECOND = 1000
STOPPED = "the chat worker was stopped before the session answered, as it is when harness web stops; this question has no answer"
STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)  # Ctrl-C, harness web's own kill, a closed terminal


def start_refusal(environ: Mapping[str, str], home: Path) -> str | None:
    """The first credential that would take the owner's login's place, as the sentence naming it; None when the login alone is there."""
    variables = forbidden_credentials_present(environ)
    if variables:
        return CREDENTIAL_REFUSED.format(name=variables[0])
    profiles = [found for pattern in PROFILE_FILES for found in sorted((home / ANTHROPIC_PROFILES).glob(pattern))]
    return PROFILE_REFUSED.format(path=profiles[0]) if profiles else None


async def beat(chat_dir: Path) -> None:
    """worker.alive holds this process's id and is written again every few seconds; the API compares its time with a probe of its own.
    Once another worker's id stands there, a newer harness web serves the queue: two would run each turn twice, so this one stops."""
    heartbeat, own = chat_dir / HEARTBEAT_FILE, str(os.getpid())
    standing = own
    while standing == own:
        await asyncio.to_thread(write_whole, heartbeat, own)
        await asyncio.sleep(HEARTBEAT_SECONDS)
        standing = await asyncio.to_thread(heartbeat.read_text)
    signal.raise_signal(signal.SIGTERM)


def cleared_queue(chat_dir: Path) -> None:
    """A turn left from an earlier start has no API waiting for it any more."""
    queue = chat_dir / QUEUE_FOLDER
    shutil.rmtree(queue, ignore_errors=True)
    queue.mkdir(parents=True)


class TurnLogLine(FrozenModel):
    """One turn as the worker's log keeps it: how it ended and what the session was offered, never the owner's words or the reply."""

    at: str
    turn_id: str
    status: ChatStatus
    offered_tools: list[str]
    model: str
    duration_ms: int


def logged(chat_dir: Path, line: TurnLogLine) -> None:
    log = chat_dir / LOG_FILE
    kept = log.read_text(encoding="utf-8").splitlines()[-(LOG_LINES_KEPT - 1):] if log.exists() else []
    write_whole(log, "\n".join([*kept, line.model_dump_json()]) + "\n")


def taken(turn_file: Path) -> TurnInput | None:
    """A file that is not a turn, or that cannot be read, is dropped and never answered."""
    try:
        return TurnInput.model_validate_json(turn_file.read_bytes())
    except (OSError, ValidationError):
        turn_file.unlink(missing_ok=True)
        return None


async def answer(handed: Path, turn: TurnInput, chat_dir: Path, options: ClaudeAgentOptions, client_factory: ChatClientFactory,
                 deadline_seconds: float) -> None:
    """The turn's file stays while its session runs: once the pane takes it back, or the worker is stopped, the session ends there. The
    log line is written before the reply, so the API never reads a reply its line is missing for."""
    started = time.monotonic()
    session = asyncio.create_task(run_turn(client_factory, options, turn, deadline_seconds))
    try:
        while handed.exists() and not session.done():
            await asyncio.wait({session}, timeout=QUEUE_POLL_SECONDS)
    finally:
        ending = TurnEnding(outcome=ChatOutcome(status="stopped", reason=STOPPED))
        if session.done():  # an error, ClaudeSDKError or any other, fails that turn alone
            ending = failed(COULD_NOT_RUN, []) if session.exception() else session.result()
        session.cancel()  # it closes its CLI at the gather below; nothing before that awaits, so a stop there loses no answer
        awaited = handed.exists()
        handed.unlink(missing_ok=True)  # before the reply, so a turn is answered once whatever fails below
        line = TurnLogLine(at=utc_text(time.time()), turn_id=turn.turn_id, status=ending.outcome.status, offered_tools=ending.offered_tools,
                           model=options.model or CHAT_MODEL, duration_ms=round((time.monotonic() - started) * MILLISECONDS_PER_SECOND))
        logged(chat_dir, line)
        if awaited:
            write_whole(reply_file(chat_dir, turn.turn_id), ending.outcome.model_dump_json())
        await asyncio.gather(session, return_exceptions=True)


async def answer_turns(chat_dir: Path, options: ClaudeAgentOptions, client_factory: ChatClientFactory, deadline_seconds: float) -> None:
    """One turn at a time, in the order of their names; the pane sends one turn at a time anyway."""
    queue, serving = chat_dir / QUEUE_FOLDER, asyncio.current_task()
    tried: set[Path] = set()  # a file that cannot be deleted stays in the queue; its turn is not put to the model again
    while not serving.cancelling():  # an error that comes out in place of a stop does not keep the worker serving
        waiting = sorted(set(queue.glob(f"*{TURN_SUFFIX}")) - tried)
        if not waiting:
            await asyncio.sleep(QUEUE_POLL_SECONDS)
            continue
        tried.add(waiting[0])
        try:
            turn = await asyncio.to_thread(taken, waiting[0])
            if turn is not None:
                await answer(waiting[0], turn, chat_dir, options, client_factory, deadline_seconds)
        except Exception:  # a queue or log the worker cannot write loses that turn alone, which the API's deadline ends
            continue


async def serve(chat_dir: Path, options: ClaudeAgentOptions, client_factory: ChatClientFactory = ClaudeSDKClient,
                deadline_seconds: float = WORKER_DEADLINE_SECONDS) -> None:
    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(beat(chat_dir))
        tasks.create_task(answer_turns(chat_dir, options, client_factory, deadline_seconds))


async def serve_until_told(chat_dir: Path, options: ClaudeAgentOptions) -> None:
    """The first stop signal ends the running session and hands its turn back; Python's own answer to a signal would leave the session's
    CLI running, and the model with it, until its answer was whole."""
    serving = asyncio.ensure_future(serve(chat_dir, options))
    for told in STOP_SIGNALS:
        asyncio.get_running_loop().add_signal_handler(told, lambda: serving.cancelling() or serving.cancel())
    with contextlib.suppress(asyncio.CancelledError):
        await serving


def main(arguments: list[str] | None = None) -> int:
    (state_dir,) = (Path(argument) for argument in (sys.argv[1:] if arguments is None else arguments))
    refusal = start_refusal(os.environ, Path.home())
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return REFUSED_EXIT
    chat_dir = state_dir / CHAT_FOLDER
    cleared_queue(chat_dir)
    options = chat_options(chat_dir, system_prompt(HarnessLayout.of_this_copy().root / ENTRY_FILE))
    asyncio.run(serve_until_told(chat_dir, options))
    return 0


if __name__ == "__main__":
    sys.exit(main())
