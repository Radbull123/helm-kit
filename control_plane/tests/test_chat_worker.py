"""The chat worker harness web starts, `python -I -m harness_control_plane.chat.worker <state>`: as a process, it
starts only on the owner's Claude login; on an event loop of the test, the queue it serves."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKError

from control_plane.tests.chat_runs import (ANSWER, QUESTION, INIT_ONLY, ScriptedChatClient, ScriptedConverseRunner, answered_with, chat_app, chat_page, memory_head,
                                           running_worker, scripted_sdk)  # noqa: F401 - a fixture registers by being imported
from control_plane.tests.control_plane_runs import PUBLIC_PORT, stop_in_session, wait_until
from control_plane.tests.loop_runs import eventually, in_own_loop
from control_plane.tests.owner_memory import OWNER_QUESTION
from control_plane.tests.owner_runs import (HOLD_SECONDS, MovableClock, attempt_results, owner_key_set,  # noqa: F401 - fixtures register by being imported
                                            owner_project)
from harness_control_plane.chat.host_worker_agent import HostWorkerAgent
from harness_control_plane.chat.queue import CHAT_FOLDER, QUEUE_FOLDER, REPLY_SUFFIX, reply_file, turn_file, write_whole
from harness_control_plane.chat.session import ChatClient, chat_options
from harness_control_plane.chat.worker import WORKER_DEADLINE_SECONDS, answer_turns
from harness_control_plane.layout import ProjectLocations
from harness_control_plane.memory.reader import CachedIndexReader
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.attempts import AttemptLog
from harness_control_plane.owner.forms import ChatForm
from harness_control_plane.owner.sessions import OwnerSession
from harness_control_plane.services.chat import ChatService
from harness_control_plane.services.chat_port import ChatOutcome, TurnInput
from harness_control_plane.services.owner_port import CliResult
from harness_control_plane.settings import WebSettings

WORKER = [sys.executable, "-I", "-m", "harness_control_plane.chat.worker"]
EXIT_SECONDS = 10  # a refusal is printed before anything else is done
ALIVE_SECONDS = 30  # the first heartbeat is written as the loop starts; the ceiling allows for a slow start on a loaded machine
REFUSED_EXIT = 2
HEARTBEAT = Path("control-pane") / "chat" / "worker.alive"


class WorkerPlace(FrozenModel):
    """A home of the worker's own, the project's state folder and its Claude profile, each in the test's folder."""

    home: Path
    state: Path
    profile: Path

    def heartbeat(self) -> Path:
        return self.state / HEARTBEAT

    def environ(self, added: dict[str, str]) -> dict[str, str]:
        """What harness web's `env -i` passes, and what a case adds to it."""
        return {"PATH": os.environ["PATH"], "HOME": str(self.home), "LANG": "C.UTF-8", "CLAUDE_CONFIG_DIR": str(self.profile), **added}


@pytest.fixture
def place(tmp_path: Path) -> WorkerPlace:
    found = WorkerPlace(home=tmp_path / "home", state=tmp_path / "project" / ".harness" / "state",
                        profile=tmp_path / "home" / ".claude-work")
    for folder in (found.state, found.profile):
        folder.mkdir(parents=True)
    return found


class Finished(FrozenModel):
    exit_code: int
    stdout: str
    stderr: str


def worker_command(place: WorkerPlace) -> list[str]:
    return [*WORKER, str(place.state)]


def run_worker(place: WorkerPlace, added: dict[str, str]) -> Finished:
    """A worker that must stop by itself; one still running after EXIT_SECONDS is killed and fails the case."""
    process = subprocess.Popen(worker_command(place), env=place.environ(added), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=EXIT_SECONDS)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        raise AssertionError("the worker kept running where it had to stop") from None
    return Finished(exit_code=process.returncode, stdout=stdout, stderr=stderr)


def an_api_key(place: WorkerPlace) -> dict[str, str]:
    return {"ANTHROPIC_API_KEY": "sk-ant-invented-for-the-test"}


def an_anthropic_profile(place: WorkerPlace) -> dict[str, str]:
    profile = place.home / ".config" / "anthropic" / "active_config"
    profile.parent.mkdir(parents=True)
    profile.write_text("work\n")
    return {}


@pytest.mark.parametrize(("planted", "named", "fix"), [
    pytest.param(an_api_key, "ANTHROPIC_API_KEY", "unset it", id="an API key in its environment"),
    pytest.param(an_anthropic_profile, ".config/anthropic/active_config", "ant auth logout", id="an Anthropic profile in its home"),
])
def test_chat_worker__when_a_credential_could_take_the_login_s_place__then_it_refuses_to_start_naming_it_and_the_fix(
    place, planted, named, fix
):
    finished = run_worker(place, planted(place))

    assert (finished.exit_code, named in finished.stderr, fix in finished.stderr, place.heartbeat().exists()) == (
        REFUSED_EXIT, True, True, False), finished


def test_chat_worker__when_only_the_login_is_there__then_it_beats_a_heartbeat_holding_its_pid(place):
    process = subprocess.Popen(worker_command(place), env=place.environ({}), stdin=subprocess.DEVNULL, start_new_session=True)
    try:
        wait_until(place.heartbeat().exists, ALIVE_SECONDS, "the worker's first heartbeat")
        beat = place.heartbeat().read_text()
    finally:
        stop_in_session(process)

    assert beat == str(process.pid)


STALE_BY_SECONDS = 16  # one second past the 15 a heartbeat may lag the API's probe
CHAT_START_ROUTE, CHAT_TURN_ROUTE = (f"/api/owner/chat/{OWNER_QUESTION}/{end}" for end in ("start", "turns"))
A_LOGIN = OwnerSession(session_id="invented-login", created=0.0)
TURN = TurnInput(turn_id="3f2a9c0e5b7d41a6a2c4e8f0b1d3c5e7", record_text=f"# {OWNER_QUESTION} · May the team send invoices by email?",
                 conversation_text="", owner_text=QUESTION)


def handed_over(chat_dir: Path, turn: TurnInput) -> ChatOutcome:
    """One turn through the real queue, bounded, so a worker that stopped serving fails the case instead of hanging it."""
    return in_own_loop(asyncio.wait_for(HostWorkerAgent(chat_dir).run(turn), HOLD_SECONDS))


@pytest.mark.usefixtures("owner_key_set")
def test_chat_turn__when_the_host_worker_beats__then_its_session_answers_through_the_queue(owner_project, running_worker):
    chat_dir = owner_project.state_dir / CHAT_FOLDER
    running_worker(chat_dir, scripted_sdk(answered_with(ANSWER)))
    wait_until((chat_dir / "worker.alive").exists, ALIVE_SECONDS, "the worker's first heartbeat")
    clock, runner = MovableClock(), ScriptedConverseRunner()

    reply = chat_page(chat_app(owner_project, HostWorkerAgent(chat_dir), runner, clock), clock).send(OWNER_QUESTION, QUESTION)

    (sent,) = runner.calls
    assert (reply.status_code, reply.json()["status"], ANSWER in sent.body.decode("utf-8"), sorted((chat_dir / "queue").iterdir())) == (
        200, "answered", True, [])


@pytest.mark.usefixtures("owner_key_set")
def test_chat_turn__when_the_worker_s_heartbeat_is_16_seconds_old__then_it_is_refused_naming_harness_web_and_nothing_is_handed_on(
    owner_project, git_environ
):
    queue = owner_project.state_dir / CHAT_FOLDER / "queue"
    queue.mkdir(parents=True)
    heartbeat = queue.parent / "worker.alive"
    heartbeat.write_text("4242")
    stale = time.time() - STALE_BY_SECONDS
    os.utime(heartbeat, (stale, stale))
    head = memory_head(owner_project, git_environ)
    clock, runner = MovableClock(), ScriptedConverseRunner()

    reply = chat_page(chat_app(owner_project, HostWorkerAgent(queue.parent), runner, clock), clock, start=None).send(OWNER_QUESTION, QUESTION)

    assert (reply.status_code, reply.json().get("reason"), "harness web" in reply.json().get("detail", "")) == (503, "chat worker", True)
    assert (runner.calls, sorted(queue.iterdir()), memory_head(owner_project, git_environ)) == ([], [], head)


TURN_GOING_ON = TURN.model_copy(update={"conversation_text": "Only the invoices already paid go by email."})


def test_chat_worker__when_it_answers_a_turn__then_the_turn_s_words_reach_the_session_s_prompt_and_none_reach_its_log_line(
    tmp_path, running_worker
):
    chat_dir = tmp_path / "state" / CHAT_FOLDER
    session = ScriptedChatClient(answered_with(ANSWER))
    running_worker(chat_dir, lambda options: session)

    handed_over(chat_dir, TURN_GOING_ON)

    log = (chat_dir / "worker.log").read_text()
    line = json.loads(log.splitlines()[-1])
    assert {name: line[name] for name in ("turn_id", "status", "offered_tools", "model")} == {
        "turn_id": TURN.turn_id, "status": "answered", "offered_tools": [], "model": "claude-sonnet-5-5"}
    (prompt,) = session.prompts
    turn_words = (TURN_GOING_ON.record_text, TURN_GOING_ON.conversation_text, TURN_GOING_ON.owner_text)
    assert ([words in prompt for words in turn_words], [words in log for words in (*turn_words, ANSWER, OWNER_QUESTION)]) == (
        [True, True, True], [False, False, False, False, False])


def a_turn_whose_id_is_a_path(tmp_path: Path) -> str:
    """Absolute, so a reply named from it would land outside the queue, in the test's own folder."""
    return TURN.model_copy(update={"turn_id": str(tmp_path / "outside")}).model_dump_json()


@pytest.mark.parametrize("not_a_turn_text", [
    pytest.param(lambda tmp_path: "not a turn", id="text that is not a turn"),
    pytest.param(a_turn_whose_id_is_a_path, id="a turn whose id is a path, not 32 hex"),
])
def test_chat_worker__when_a_queued_file_is_not_a_turn__then_it_drops_it_writes_no_reply_for_it_and_answers_the_next(
    tmp_path, running_worker, not_a_turn_text
):
    chat_dir = tmp_path / "state" / CHAT_FOLDER
    not_a_turn = chat_dir / "queue" / f"{'0' * 32}.turn.json"  # sorts before every other turn, so it is taken first
    not_a_turn.parent.mkdir(parents=True)
    not_a_turn.write_text(not_a_turn_text(tmp_path))
    running_worker(chat_dir, scripted_sdk(answered_with(ANSWER)))

    outcome = handed_over(chat_dir, TURN)

    assert (outcome.status, outcome.text, not_a_turn.exists(), sorted(tmp_path.rglob(f"*{REPLY_SUFFIX}"))) == (
        "answered", ANSWER, False, [])


def cancelled_turn(owner_project: ProjectLocations, runner: ScriptedConverseRunner, reply: str | None) -> list[Path]:
    """A turn cancelled, as a forced stop of the API cancels it, once it is in the queue with this reply beside it; the files it leaves there."""
    chat_dir = owner_project.state_dir / CHAT_FOLDER
    queue = chat_dir / "queue"
    queue.mkdir(parents=True)
    (chat_dir / "worker.alive").write_text("4242")  # a fresh heartbeat from a worker that never reads its queue
    clock = MovableClock()
    settings = WebSettings(project=owner_project, port=PUBLIC_PORT, refresh_seconds=0)

    async def scenario() -> list[Path]:
        chat = ChatService(agent=HostWorkerAgent(chat_dir), runner=runner, reader=await CachedIndexReader.open(settings, clock),
                           log=AttemptLog(owner_project.state_dir, clock), settings=settings, clock=clock)
        await chat.start(CHAT_START_ROUTE, OWNER_QUESTION, A_LOGIN)
        waiting = asyncio.create_task(chat.turn(CHAT_TURN_ROUTE, OWNER_QUESTION, ChatForm(text=QUESTION), A_LOGIN))
        await eventually(lambda: any(queue.glob("*.turn.json")), HOLD_SECONDS, "the turn handed to the queue, written whole")
        if reply is not None:
            (handed,) = queue.glob("*.turn.json")
            write_whole(handed.with_name(handed.name.replace(".turn.json", REPLY_SUFFIX)), reply)
        waiting.cancel()  # nothing is awaited since the reply came, so the API has not seen it
        with contextlib.suppress(asyncio.CancelledError):
            await waiting
        return sorted(queue.iterdir())

    return in_own_loop(scenario())


@pytest.mark.parametrize("reply", [None, '{"status":"answ'], ids=["with no reply yet", "with a reply that cannot be read"])
def test_chat_turn__when_its_hand_off_is_cancelled__then_no_file_stays_in_the_queue_nothing_is_written_and_its_attempts_line_reads_stopped(
    owner_project, reply
):
    runner = ScriptedConverseRunner()

    left = cancelled_turn(owner_project, runner, reply)

    assert (left, runner.calls, attempt_results(owner_project)[-1:]) == ([], [], ["stopped"])


def test_chat_turn__when_a_forced_stop_cancels_it_once_the_session_has_answered__then_the_answer_is_written_in_one_attempt_at_most(owner_project):
    runner = ScriptedConverseRunner(answer=CliResult(status="refused", reason="the memory is busy with another write"))

    left = cancelled_turn(owner_project, runner, ChatOutcome(status="answered", text=ANSWER).model_dump_json())

    assert (left, [ANSWER in seen.body.decode("utf-8") for seen in runner.calls]) == ([], [True])


COULD_NOT_RUN = "could not run"  # the words that tell this ending from the others
NEXT_TURN = TURN.model_copy(update={"turn_id": "9b8a7c6d5e4f40312a1b2c3d4e5f6a7b"})


def raises_then_answers(error: Exception) -> Callable[[ClaudeAgentOptions], ChatClient]:
    """The first turn's client raises at connect, as an SDK error or a bug below the SDK would; every later client answers."""
    failing = iter([ScriptedChatClient([], connect_error=error)])
    return lambda options: next(failing, None) or ScriptedChatClient(answered_with(ANSWER))


@pytest.mark.parametrize("error", [ClaudeSDKError("an SDK error none of its four names"), RuntimeError("a bug below the SDK")],
                         ids=["an SDK error", "any other error"])
def test_chat_worker__when_a_session_raises_an_error_no_ending_names__then_that_turn_fails_and_the_next_is_answered(
    tmp_path, running_worker, error
):
    chat_dir = tmp_path / "state" / CHAT_FOLDER
    running_worker(chat_dir, raises_then_answers(error))

    first = handed_over(chat_dir, TURN)
    second = handed_over(chat_dir, NEXT_TURN)

    assert ((first.status, COULD_NOT_RUN in (first.reason or "")), (second.status, second.text)) == (("failed", True), ("answered", ANSWER))


NO_ACCESS_MODE = 0o000


def its_reply_cannot_be_written(chat_dir: Path) -> None:
    """A folder where the turn's reply goes, so the worker's write of it fails once its session has answered."""
    reply_file(chat_dir, TURN.turn_id).mkdir()


def its_file_cannot_be_read(chat_dir: Path) -> None:
    turn_file(chat_dir, TURN.turn_id).chmod(NO_ACCESS_MODE)


@pytest.mark.parametrize(("broken", "answered"), [
    pytest.param(its_reply_cannot_be_written, [TURN.turn_id, NEXT_TURN.turn_id], id="its reply cannot be written"),
    pytest.param(its_file_cannot_be_read, [NEXT_TURN.turn_id], id="its file cannot be read"),
])
def test_chat_worker__when_a_turn_fails_outside_its_session__then_it_is_never_answered_twice_and_the_worker_answers_the_next(
    tmp_path, running_worker, broken: Callable[[Path], None], answered
):
    chat_dir = tmp_path / "state" / CHAT_FOLDER
    (chat_dir / QUEUE_FOLDER).mkdir(parents=True)
    write_whole(turn_file(chat_dir, TURN.turn_id), TURN.model_dump_json())  # sorts before NEXT_TURN, so it is taken first
    broken(chat_dir)
    running_worker(chat_dir, scripted_sdk(answered_with(ANSWER)))

    outcome = handed_over(chat_dir, NEXT_TURN)

    log = (chat_dir / "worker.log").read_text().splitlines()
    assert (outcome.status, outcome.text, [json.loads(line)["turn_id"] for line in log]) == ("answered", ANSWER, answered)


READ_ONLY_FOLDER_MODE = 0o500
FOLDER_MODE = 0o700
LATER_TURN = TURN.model_copy(update={"turn_id": "c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5"})


def test_chat_worker__when_a_turn_s_file_cannot_be_deleted__then_the_model_is_asked_once_and_the_next_turns_are_answered(tmp_path, running_worker):
    chat_dir = tmp_path / "state" / CHAT_FOLDER
    queue = chat_dir / QUEUE_FOLDER
    queue.mkdir(parents=True)
    write_whole(turn_file(chat_dir, TURN.turn_id), TURN.model_dump_json())
    queue.chmod(READ_ONLY_FOLDER_MODE)
    sessions: list[ScriptedChatClient] = []

    def answering(options: ClaudeAgentOptions) -> ChatClient:
        sessions.append(ScriptedChatClient(answered_with(ANSWER)))
        return sessions[-1]

    running_worker(chat_dir, answering)
    try:
        wait_until(lambda: bool(sessions and sessions[0].prompts) and not sessions[0].connected, HOLD_SECONDS, "the first turn's session ended")
    finally:
        queue.chmod(FOLDER_MODE)

    outcomes = [handed_over(chat_dir, turn).status for turn in (NEXT_TURN, LATER_TURN)]

    assert (outcomes, sum(len(session.prompts) for session in sessions)) == (["answered", "answered"], 3)


class ConnectCleanupFails(ScriptedChatClient):
    """A session still connecting when the worker is stopped: its connect cleans up and fails, as the SDK's does when its own
    disconnect raises, so an Exception comes out in place of the cancellation."""

    def __init__(self) -> None:
        super().__init__([])
        self.connecting = False

    async def connect(self) -> None:
        self.connecting = True
        try:
            await asyncio.Event().wait()
        except BaseException:
            raise RuntimeError("the session's pipe is already closed") from None


@pytest.mark.parametrize(("broken", "handed_back"), [
    pytest.param(lambda chat_dir: None, True, id="and nothing else does"),
    pytest.param(its_reply_cannot_be_written, False, id="and the turn's reply cannot be written"),
])
def test_chat_worker__when_it_is_stopped_while_a_session_s_connect_cleanup_fails__then_it_stops_and_hands_the_turn_back_if_it_can(
    tmp_path, broken: Callable[[Path], None], handed_back
):
    chat_dir = tmp_path / "state" / CHAT_FOLDER
    (chat_dir / QUEUE_FOLDER).mkdir(parents=True)
    write_whole(turn_file(chat_dir, TURN.turn_id), TURN.model_dump_json())
    broken(chat_dir)
    client = ConnectCleanupFails()
    options = chat_options(chat_dir, "the chat's role")

    async def scenario() -> bool:
        serving = asyncio.create_task(answer_turns(chat_dir, options, lambda chosen: client, WORKER_DEADLINE_SECONDS))
        await eventually(lambda: client.connecting, HOLD_SECONDS, "the session started to connect")
        serving.cancel()
        ended, _ = await asyncio.wait({serving}, timeout=HOLD_SECONDS)
        serving.cancel()  # a loop that serves on past the stop is ended here, so the case fails instead of leaving it running
        with contextlib.suppress(asyncio.CancelledError, RuntimeError):
            await serving
        return serving in ended

    stopped = in_own_loop(scenario())

    reply = reply_file(chat_dir, TURN.turn_id)
    assert (stopped, turn_file(chat_dir, TURN.turn_id).exists(), reply.is_file() and '"status":"stopped"' in reply.read_text()) == (
        True, False, handed_back)


WORKER_TEST_DEADLINE_SECONDS = 0.2


class FailsWhileStopped(ScriptedChatClient):
    """A session that hangs; once it is interrupted, its stream read or its disconnect raises, as the SDK's does for an error message."""

    def __init__(self, failing_step: str) -> None:
        disconnect_error = RuntimeError("the session's pipe is already closed") if failing_step == "disconnect" else None
        super().__init__(INIT_ONLY, hangs=True, disconnect_error=disconnect_error)
        self.failing_step = failing_step

    async def receive_response(self):
        if self.failing_step == "read" and self.interrupted is not None and self.interrupted.is_set():
            raise Exception("the CLI reported an error")
        async for message in super().receive_response():
            yield message


@pytest.mark.parametrize("failing_step", ["read", "disconnect"])
def test_chat_worker__when_a_session_past_its_deadline_fails_while_it_is_stopped__then_the_turn_is_still_written_stopped(
    tmp_path, running_worker, failing_step
):
    chat_dir = tmp_path / "state" / CHAT_FOLDER
    running_worker(chat_dir, lambda options: FailsWhileStopped(failing_step), WORKER_TEST_DEADLINE_SECONDS)

    outcome = handed_over(chat_dir, TURN)

    assert outcome.status == "stopped"
