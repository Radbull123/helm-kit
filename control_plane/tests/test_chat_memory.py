"""A chat turn written by the real `harness owner converse`, from a project whose harness is a copy of this tree: what memory holds
after a turn that answered, stopped, failed, was retried, or could not be written."""

from __future__ import annotations

import asyncio
import json
import shlex
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest.mock import ANY

import pytest
from claude_agent_sdk import AssistantMessage, CLINotFoundError, ResultMessage, SystemMessage, TextBlock

from control_plane.tests.chat_runs import (ANSWER, EARLIER_CONVERSATION, EARLIER_STAMP, FAIL_FIRST_COMMIT, FOLLOW_UP, INIT_ONLY, INTERRUPTED, QUESTION, SDK_SESSION, SLOW_COMMIT, ChatPage, CliChat, ScriptedAgent,
                                           ScriptedChatClient, ScriptedConverseRunner, answered_with, blocks_in_head, chat_page, cli_chat, commit_conversation, conversation_files_in_head, head_text,
                                           running_worker, scripted_sdk, shim_pids, wrapped_cli, wrapped_runner)  # noqa: F401 - fixtures register by being imported
from control_plane.tests.control_plane_runs import wait_until
from control_plane.tests.loop_runs import is_running
from control_plane.tests.owner_memory import OWNER_QUESTION
from control_plane.tests.owner_runs import HOLD_SECONDS, LOCK, MovableClock, attempt_lines, post_form
from harness_control_plane.chat import host_worker_agent
from harness_control_plane.chat.host_worker_agent import HostWorkerAgent
from harness_control_plane.chat.queue import CHAT_FOLDER, REPLY_SUFFIX, TURN_SUFFIX, reply_file, write_whole
from harness_control_plane.chat.session import CHAT_MODEL
from harness_control_plane.owner.runner import TIMEOUT_REASON, CliRunner
from harness_control_plane.services.chat_port import ChatOutcome
from harness_control_plane.services.owner_port import CliResult
from harness_core.harness import OwnerStep, commit_stopped_text

FIRST_TURN = [{"author": "owner", "text": QUESTION}, {"author": "session", "text": ANSWER}]


def landed_once(chat: CliChat, head: str, written: dict[str, Any]) -> None:
    """The turn's attempts line reads written: answered, and the one commit since head holds its block once."""
    line = attempt_lines(chat.locations)[-1]
    new_commits = chat.git("rev-list", f"{head}..HEAD")
    assert ({name: line.get(name) for name in ("kind", "id", "result")}, len(new_commits)) == (
        {"kind": "chat", "id": OWNER_QUESTION, "result": "written: answered"}, 1), line
    assert (chat.git("rev-parse", *line["commits"]), chat.git("rev-parse", written["commit"]), blocks_in_head(chat, written["turn_id"])) == (
        new_commits, new_commits, 1)


def test_chat_turn__when_answered__then_memory_gains_one_block_in_one_commit_and_the_reply_carries_it_as_messages(cli_chat):
    head = cli_chat.git("rev-parse", "HEAD")[0]
    clock = MovableClock()

    reply = chat_page(cli_chat.app(ScriptedAgent(), clock), clock).send(OWNER_QUESTION, QUESTION)

    landed_once(cli_chat, head, reply.json())
    assert (reply.status_code, reply.json()["conversation"]) == (
        200, {"path": ANY, "size_bytes": ANY, "messages": FIRST_TURN})  # and no other field, the raw text least of all


def test_chat_turn__when_it_follows_up__then_one_block_is_appended_to_the_same_file_and_the_record_is_untouched(cli_chat):
    clock = MovableClock()
    page = chat_page(cli_chat.app(ScriptedAgent(), clock), clock)
    first = page.send(OWNER_QUESTION, QUESTION).json()
    head = cli_chat.git("rev-parse", "HEAD")[0]

    reply = page.send(OWNER_QUESTION, FOLLOW_UP)

    landed_once(cli_chat, head, reply.json())
    shown = reply.json()["conversation"]
    assert (shown["path"], cli_chat.git("diff", "--name-only", head, "HEAD")) == (first["conversation"]["path"], [shown["path"]])
    assert shown["messages"] == [*FIRST_TURN, {"author": "owner", "text": FOLLOW_UP}, {"author": "session", "text": ANSWER}]


def test_chat__when_it_is_started_finished_and_started_again__then_each_start_opens_a_conversation_of_its_own(cli_chat):
    commit_conversation(cli_chat.locations, cli_chat.environ, OWNER_QUESTION, EARLIER_STAMP, EARLIER_CONVERSATION)
    clock, agent = MovableClock(), ScriptedAgent()
    page = chat_page(cli_chat.app(agent, clock), clock, start=None)

    opened = page.press("start").json()["conversation"]
    first, second = (page.send(OWNER_QUESTION, words).json()["conversation"]["path"] for words in (QUESTION, FOLLOW_UP))
    finished = page.press("finish").json()
    page.press("start")
    after = page.send(OWNER_QUESTION, QUESTION).json()["conversation"]["path"]

    assert (opened, first == second, finished["open"], finished["conversation"]["path"]) == (None, True, False, first)
    assert conversation_files_in_head(cli_chat) == [f"conversations/{OWNER_QUESTION}/{EARLIER_STAMP}.md", first, after]
    assert [QUESTION in turn.conversation_text for turn in agent.turns] == [False, True, False]  # only the follow-up goes on with a conversation


WRITTEN_WITHIN_SECONDS = 60.0  # the real CLI's commit, slow on a loaded machine; what has to be quick is asked by itself


def test_chat_start__when_the_finished_turn_is_still_being_saved__then_the_next_turn_opens_a_conversation_of_its_own(cli_chat):
    clock, agent = MovableClock(), ScriptedAgent(held=True)
    page = chat_page(cli_chat.app(agent, clock), clock)

    with ThreadPoolExecutor(max_workers=2) as tabs:
        sending = tabs.submit(page.send, OWNER_QUESTION, QUESTION)
        assert agent.started.wait(HOLD_SECONDS)
        finishing = tabs.submit(page.press, "finish")
        wait_until(lambda: attempt_lines(cli_chat.locations)[-1]["result"] == "finished", HOLD_SECONDS, "Finish taken")
        assert not sending.done(), "the finished turn was saved before Start could be pressed"
        page.press("start")
        agent.release.set()
        first = sending.result(WRITTEN_WITHIN_SECONDS).json()["conversation"]["path"]
        finishing.result(WRITTEN_WITHIN_SECONDS)
    second = page.send(OWNER_QUESTION, FOLLOW_UP).json()["conversation"]["path"]

    assert (first != second, conversation_files_in_head(cli_chat)) == (True, [first, second])


KILLED_WRITE_STAMP = "20261216T090000Z"
HEAD_MOVED_REASON = commit_stopped_text(OwnerStep(label="conversation", build=lambda: None, planned_from={}),
                                        RuntimeError("git went away"), head_moved=True)


def the_record_moves_away(chat: CliChat) -> None:
    chat.git("rm", "--quiet", f"inbox/helm/{OWNER_QUESTION}.md")
    chat.git("commit", "--quiet", "--no-verify", "-m", "the question moves out of this memory")


def a_killed_write_s_leftover(chat: CliChat) -> None:
    """What a write the runner killed after its block reached the disk leaves: a block file HEAD's record does not name."""
    leftover = chat.memory / "conversations" / OWNER_QUESTION / f"{KILLED_WRITE_STAMP}.md"
    leftover.parent.mkdir(parents=True)
    leftover.write_text("<!-- turn 8c1d4e2f6a0b4c3d9e7f1a2b3c4d5e6f -->\n**Owner** · 2026-12-16T09:00:00Z\n\nA turn whose commit never ran.\n\n")


@pytest.mark.parametrize(("before_the_write", "named"), [
    pytest.param(the_record_moves_away, OWNER_QUESTION, id="the record moved away during the session"),
    pytest.param(a_killed_write_s_leftover, "harness doctor", id="a killed write's leftover on disk"),
])
def test_chat_turn__when_memory_cannot_take_it__then_it_is_reported_not_written_with_the_reply_and_memory_is_unchanged(
    cli_chat, before_the_write: Callable[[CliChat], None], named
):
    heads: list[str] = []

    def at_the_session_s_end() -> None:
        before_the_write(cli_chat)
        heads.append(cli_chat.git("rev-parse", "HEAD")[0])

    clock = MovableClock()
    page = chat_page(cli_chat.app(ScriptedAgent(on_run=at_the_session_s_end), clock), clock)

    reply = page.send(OWNER_QUESTION, QUESTION)

    problem = reply.json()
    assert (reply.status_code, problem.get("reason"), named in problem.get("detail", ""), problem.get("reply")) == (
        502, "not written", True, ANSWER)
    assert (cli_chat.git("rev-parse", "HEAD"), conversation_files_in_head(cli_chat)) == (heads, [])
    line = attempt_lines(cli_chat.locations)[-1]
    assert problem["detail"].startswith(line["result"])  # the attempts line carries the CLI's reason, as the reply's sentence does


@pytest.mark.parametrize("unsettled", [
    pytest.param(CliResult(status="refused", reason=HEAD_MOVED_REASON), id="the CLI says the turn may be written"),
    pytest.param(CliResult(status="stopped", reason=TIMEOUT_REASON), id="the CLI was stopped before it answered"),
])
def test_chat_turn__when_every_attempt_leaves_it_unsettled__then_it_is_not_answered_as_written_or_as_not_written(cli_chat, unsettled):
    clock = MovableClock()
    page = chat_page(cli_chat.app(ScriptedAgent(), clock, ScriptedConverseRunner(unsettled)), clock)

    reply = page.send(OWNER_QUESTION, QUESTION)

    problem = reply.json()
    assert (reply.status_code, problem.get("reason"), unsettled.reason in problem.get("detail", ""), "may have been written" in problem.get("detail", "")) == (
        502, None, True, True)
    assert attempt_lines(cli_chat.locations)[-1]["result"].startswith("may be written")


def test_chat_turn__when_an_attempt_left_it_unsettled_and_a_later_one_is_refused_before_checking_head__then_it_is_still_not_reported_not_written(
    cli_chat
):
    clock = MovableClock()
    runner = ScriptedConverseRunner(CliResult(status="refused", reason=HEAD_MOVED_REASON), then=CliResult(status="refused", reason="the memory is locked"))
    page = chat_page(cli_chat.app(ScriptedAgent(), clock, runner), clock)

    reply = page.send(OWNER_QUESTION, QUESTION)

    assert (reply.status_code, reply.json().get("reason"), "may have been written" in reply.json().get("detail", ""), len(runner.calls)) == (
        502, None, True, 3)
    assert attempt_lines(cli_chat.locations)[-1]["result"].startswith("may be written")


SLOW_COMMIT_SECONDS = 5
CLI_GIT_LIMIT_SECONDS = "2"  # with the 5 s the CLI adds, 7 s fit in the runner's 10, so every commit is started and then stopped
SHORT_RUNNER_LIMIT_SECONDS = 10.0


def a_commit_that_fails_once(folder: Path, chat: CliChat) -> CliRunner:
    on_commit = FAIL_FIRST_COMMIT.format(mark=shlex.quote(str(folder / "failed-once")))
    return wrapped_runner(chat, wrapped_cli(folder, chat, on_commit=on_commit))


def an_answer_lost_after_the_commit(folder: Path, chat: CliChat) -> CliRunner:
    return wrapped_runner(chat, wrapped_cli(folder, chat, garble_first_answer=True))


@pytest.mark.parametrize("failing_once", [a_commit_that_fails_once, an_answer_lost_after_the_commit],
                         ids=["a commit that fails once", "an answer lost after its commit"])
def test_chat_turn__when_its_write_fails_once__then_it_is_retried_under_the_same_turn_id_and_lands_once(cli_chat, tmp_path, failing_once):
    runner = failing_once(tmp_path / "cli", cli_chat)
    head = cli_chat.git("rev-parse", "HEAD")[0]
    clock = MovableClock()

    reply = chat_page(cli_chat.app(ScriptedAgent(), clock, runner), clock).send(OWNER_QUESTION, QUESTION)

    assert (reply.status_code, blocks_in_head(cli_chat, reply.json().get("turn_id", "")), len(cli_chat.git("rev-list", f"{head}..HEAD"))) == (
        200, 1, 1)
    assert attempt_lines(cli_chat.locations)[-1]["result"] == "written: answered"  # the retry settled it; a lost answer is not an answered turn


def test_chat_turn__when_every_commit_outlasts_git_s_limit__then_it_is_not_written_and_never_lands_later(cli_chat, tmp_path):
    folder = tmp_path / "cli"
    on_commit = SLOW_COMMIT.format(pids=shlex.quote(str(folder / "commit.pids")), seconds=SLOW_COMMIT_SECONDS)
    runner = wrapped_runner(cli_chat, wrapped_cli(folder, cli_chat, on_commit=on_commit, added={"HARNESS_GIT_TIMEOUT_SECONDS": CLI_GIT_LIMIT_SECONDS}),
                            SHORT_RUNNER_LIMIT_SECONDS)
    head = cli_chat.git("rev-parse", "HEAD")
    clock = MovableClock()

    reply = chat_page(cli_chat.app(ScriptedAgent(), clock, runner), clock).send(OWNER_QUESTION, QUESTION)
    wait_until(lambda: not any(is_running(pid) for pid in shim_pids(folder)), SLOW_COMMIT_SECONDS + SHORT_RUNNER_LIMIT_SECONDS,
               "every git commit the CLI started gone")

    assert (reply.status_code, reply.json().get("reason"), len(shim_pids(folder)) > 0) == (502, "not written", True)
    assert (cli_chat.git("rev-parse", "HEAD"), conversation_files_in_head(cli_chat)) == (head, [])


STOPPED_SENTENCE = "the session did not answer within 120 seconds; send again"  # written out, so a changed sentence goes red here
API_TEST_DEADLINE_SECONDS = 0.3


def answered_in_the_worker_s_place(chat_dir: Path) -> None:
    """A reply to every turn still waiting, so a send the API never stopped ends and its case fails instead of hanging."""
    for waiting in (chat_dir / "queue").glob(f"*{TURN_SUFFIX}"):
        turn_id = waiting.name.removesuffix(TURN_SUFFIX)
        write_whole(reply_file(chat_dir, turn_id), ChatOutcome(status="failed", reason="the test answered it").model_dump_json())


def test_chat_turn__when_the_worker_never_replies__then_the_api_stops_at_its_deadline_and_writes_the_turn_stopped(cli_chat):
    chat_dir = cli_chat.locations.state_dir / CHAT_FOLDER
    (chat_dir / "queue").mkdir(parents=True)
    (chat_dir / "worker.alive").write_text("4242")  # a fresh heartbeat from a worker that never reads its queue
    clock = MovableClock()
    page = chat_page(cli_chat.app(HostWorkerAgent(chat_dir, deadline_seconds=API_TEST_DEADLINE_SECONDS), clock), clock)

    with ThreadPoolExecutor(max_workers=1) as tab:
        sending = tab.submit(page.send, OWNER_QUESTION, QUESTION)
        try:
            reply = sending.result(HOLD_SECONDS)
        except TimeoutError:
            answered_in_the_worker_s_place(chat_dir)
            raise AssertionError(f"the API did not stop the turn within {HOLD_SECONDS} s") from None

    written = reply.json()
    assert (reply.status_code, written["status"], written["reason"], sorted((chat_dir / "queue").iterdir())) == (200, "stopped", STOPPED_SENTENCE, [])
    assert STOPPED_SENTENCE in head_text(cli_chat, written["conversation"]["path"])


WORKER_TEST_DEADLINE_SECONDS = 0.2
API_WAITS_SECONDS = 5.0  # the API's own deadline, far past the worker's: a worker that stops the turn itself logs well inside it
API_WAITS_MS = API_WAITS_SECONDS * 1000
WEDGED_API_WAITS_SECONDS = 10.0  # past the worker's deadline plus its DRAIN_SECONDS of 5 s
WEDGED_API_WAITS_MS = WEDGED_API_WAITS_SECONDS * 1000
HEARTBEAT_SECONDS = 6.0
INTERRUPTED_WITHIN_SECONDS = 2.0  # the worker looks every 0.25 s; far under its HOLD_SECONDS deadline


class WedgedClient(ScriptedChatClient):
    """A session whose connect or interrupt never returns: the SDK waits on a control reply this stands in for."""

    def __init__(self, wedged_step: str) -> None:
        super().__init__(INIT_ONLY, hangs=True)
        self.wedged_step = wedged_step

    async def connect(self) -> None:
        if self.wedged_step == "connect":
            await asyncio.Event().wait()
        await super().connect()

    async def interrupt(self) -> None:
        if self.wedged_step == "interrupt":
            await asyncio.Event().wait()
        await super().interrupt()


def worker_line(chat_dir: Path) -> dict[str, Any]:
    """The last turn's log line, or nothing when the worker has written none."""
    log = chat_dir / "worker.log"
    return json.loads(log.read_text().splitlines()[-1]) if log.exists() else {}


def test_chat_turn__when_the_session_does_not_answer_in_time__then_the_worker_stops_it_and_it_is_written_stopped(cli_chat, running_worker):
    chat_dir = cli_chat.locations.state_dir / CHAT_FOLDER
    running_worker(chat_dir, scripted_sdk(INIT_ONLY, hangs=True), WORKER_TEST_DEADLINE_SECONDS)
    wait_until((chat_dir / "worker.alive").exists, HEARTBEAT_SECONDS, "the worker's first heartbeat")
    clock = MovableClock()
    agent = HostWorkerAgent(chat_dir, deadline_seconds=API_WAITS_SECONDS)

    reply = chat_page(cli_chat.app(agent, clock), clock).send(OWNER_QUESTION, QUESTION)

    written = reply.json()
    line = worker_line(chat_dir)
    assert (reply.status_code, written["status"], written["reason"], line.get("status"), line.get("duration_ms", API_WAITS_MS) < API_WAITS_MS) == (
        200, "stopped", STOPPED_SENTENCE, "stopped", True)
    assert f"· stopped\n\n{STOPPED_SENTENCE}" in head_text(cli_chat, written["conversation"]["path"])


@pytest.mark.parametrize("wedged_step", ["connect", "interrupt"])
def test_chat_turn__when_the_session_wedges_in_time__then_the_turn_is_written_stopped_within_the_bound_and_the_worker_serves_on(
    cli_chat, running_worker, wedged_step
):
    chat_dir = cli_chat.locations.state_dir / CHAT_FOLDER
    sessions = iter([WedgedClient(wedged_step), ScriptedChatClient(answered_with(ANSWER))])
    running_worker(chat_dir, lambda options: next(sessions), WORKER_TEST_DEADLINE_SECONDS)
    wait_until((chat_dir / "worker.alive").exists, HEARTBEAT_SECONDS, "the worker's first heartbeat")
    clock = MovableClock()
    page = chat_page(cli_chat.app(HostWorkerAgent(chat_dir, deadline_seconds=WEDGED_API_WAITS_SECONDS), clock), clock)

    reply = page.send(OWNER_QUESTION, QUESTION)
    line = worker_line(chat_dir)
    follow_up = page.send(OWNER_QUESTION, FOLLOW_UP)

    written = reply.json()
    assert (reply.status_code, written["status"], written["reason"], line.get("status"), line.get("duration_ms", WEDGED_API_WAITS_MS) < WEDGED_API_WAITS_MS,
            follow_up.json()["status"]) == (200, "stopped", STOPPED_SENTENCE, "stopped", True, "answered")


FINISH_SENTENCE = "Finish was pressed before the session answered; this question has no answer"  # both as the record and the README say them
LOCK_SENTENCE = "the Control Plane was locked before the session answered; this question has no answer"


def presses_finish(page: ChatPage) -> None:
    page.press("finish")


def presses_lock(page: ChatPage) -> None:
    post_form(page.client, LOCK, {"csrf": page.login.csrf}, page.login.headers())


@pytest.mark.parametrize(("ends", "sentence"), [(presses_finish, FINISH_SENTENCE), (presses_lock, LOCK_SENTENCE)], ids=["Finish", "Lock"])
def test_chat_turn__when_the_owner_ends_the_chat_while_it_runs__then_its_session_is_interrupted_and_memory_holds_it_stopped_naming_who_ended_it(
    cli_chat, running_worker, ends, sentence
):
    chat_dir = cli_chat.locations.state_dir / CHAT_FOLDER
    session = ScriptedChatClient(INIT_ONLY, hangs=True)
    running_worker(chat_dir, lambda options: session, HOLD_SECONDS)  # so a session nobody ends fails the case and does not hang it
    wait_until((chat_dir / "worker.alive").exists, HEARTBEAT_SECONDS, "the worker's first heartbeat")
    clock = MovableClock()
    page = chat_page(cli_chat.app(HostWorkerAgent(chat_dir), clock), clock)

    with ThreadPoolExecutor(max_workers=1) as tab:
        sending = tab.submit(page.send, OWNER_QUESTION, QUESTION)
        wait_until(lambda: bool(session.prompts), HOLD_SECONDS, "the session asked")
        ends(page)
        wait_until(session.interrupted.is_set, INTERRUPTED_WITHIN_SECONDS, "the session interrupted")
        written = sending.result(WRITTEN_WITHIN_SECONDS).json()

    assert (written["status"], written["reason"]) == ("stopped", sentence)
    assert f"· stopped\n\n{sentence}" in head_text(cli_chat, written["conversation"]["path"])


def test_chat_turn__when_finish_comes_once_the_session_has_answered__then_memory_holds_the_answer(cli_chat, running_worker, monkeypatch):
    monkeypatch.setattr(host_worker_agent, "REPLY_POLL_SECONDS", HOLD_SECONDS)  # the API does not look at the reply again before Finish
    chat_dir = cli_chat.locations.state_dir / CHAT_FOLDER
    running_worker(chat_dir, scripted_sdk(answered_with(ANSWER)))
    wait_until((chat_dir / "worker.alive").exists, HEARTBEAT_SECONDS, "the worker's first heartbeat")
    clock = MovableClock()
    page = chat_page(cli_chat.app(HostWorkerAgent(chat_dir), clock), clock)

    with ThreadPoolExecutor(max_workers=1) as tab:
        sending = tab.submit(page.send, OWNER_QUESTION, QUESTION)
        wait_until(lambda: any((chat_dir / "queue").glob(f"*{REPLY_SUFFIX}")), HOLD_SECONDS, "the worker's reply")
        finished = page.press("finish").json()
        written = sending.result(WRITTEN_WITHIN_SECONDS).json()

    assert (written["status"], finished["open"], finished["conversation"]["messages"]) == ("answered", False, FIRST_TURN)


COULD_NOT_RUN = "could not run"  # the words that tell each ending from the others
TOOLS_OFFERED = "offered tools"
MODEL_ERROR = "ended the turn with an error"
DEFAULT_LOGIN = ("the profile ~/.claude is", "run env -u CLAUDE_CONFIG_DIR claude auth login, then")
OTHER_LOGIN = ("the profile ~/.claude-work is", "run CLAUDE_CONFIG_DIR=~/.claude-work claude auth login, then")
OFFERED_ANSWER = "An answer the session must not keep."
LOGIN_REFUSED = [SystemMessage(subtype="init", data={"tools": []}),
                 ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=True, num_turns=1, session_id=SDK_SESSION,
                               api_error_status=401)]
LOGIN_REPORTED = [*INIT_ONLY, AssistantMessage(content=[TextBlock(text="Not logged in")], model=CHAT_MODEL, error="authentication_failed"),
                  ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=True, num_turns=1, session_id=SDK_SESSION)]
NO_TOOLS_LIST = [SystemMessage(subtype="init", data={}), *answered_with(OFFERED_ANSWER)[1:]]
NO_INIT = answered_with(OFFERED_ANSWER)[1:]


@pytest.fixture
def profile_folder(request, cli_chat, monkeypatch) -> None:
    """The variable as harness web hands it to the worker: left out for the default profile, else the profile's folder."""
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    if request.param is not None:
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(Path.home() / request.param))


@pytest.mark.parametrize(("sdk", "profile_folder", "says"), [
    pytest.param(scripted_sdk(LOGIN_REFUSED), None, DEFAULT_LOGIN, id="a login the API refuses, on the default profile"),
    pytest.param(scripted_sdk(LOGIN_REPORTED), ".claude-work", OTHER_LOGIN, id="a login the session reports missing, on another"),
], indirect=["profile_folder"])
@pytest.mark.usefixtures("profile_folder")
def test_chat_turn__when_the_login_fails__then_it_is_written_failed_naming_the_profile_and_its_login_command_and_no_home_path(
    cli_chat, running_worker, sdk, says
):
    chat_dir = cli_chat.locations.state_dir / CHAT_FOLDER
    running_worker(chat_dir, sdk)
    wait_until((chat_dir / "worker.alive").exists, HEARTBEAT_SECONDS, "the worker's first heartbeat")
    clock = MovableClock()

    reply = chat_page(cli_chat.app(HostWorkerAgent(chat_dir, deadline_seconds=API_WAITS_SECONDS), clock), clock).send(OWNER_QUESTION, QUESTION)

    block = head_text(cli_chat, reply.json()["conversation"]["path"])
    assert (reply.json()["status"], [part in block for part in says], str(Path.home()) in block) == ("failed", [True, True], False)


@pytest.mark.parametrize(("sdk", "says", "never"), [
    pytest.param(scripted_sdk([], connect_error=CLINotFoundError()), (COULD_NOT_RUN,), (), id="a session that cannot start"),
    pytest.param(scripted_sdk(answered_with(OFFERED_ANSWER, tools=["Bash"])), (TOOLS_OFFERED,), (OFFERED_ANSWER,), id="an init that lists a tool"),
    pytest.param(scripted_sdk(NO_TOOLS_LIST), (COULD_NOT_RUN,), (OFFERED_ANSWER,), id="an init with no tools list"),
    pytest.param(scripted_sdk(NO_INIT), (COULD_NOT_RUN,), (OFFERED_ANSWER,), id="no init at all"),
    pytest.param(scripted_sdk([*INIT_ONLY, INTERRUPTED]), (MODEL_ERROR,), (), id="an error result"),
])
def test_chat_turn__when_the_session_ends_in_an_error__then_it_is_written_failed_with_its_sentence_and_no_absolute_path(
    cli_chat, running_worker, sdk, says, never
):
    chat_dir = cli_chat.locations.state_dir / CHAT_FOLDER
    running_worker(chat_dir, sdk)
    wait_until((chat_dir / "worker.alive").exists, HEARTBEAT_SECONDS, "the worker's first heartbeat")
    clock = MovableClock()
    agent = HostWorkerAgent(chat_dir, deadline_seconds=API_WAITS_SECONDS)

    reply = chat_page(cli_chat.app(agent, clock), clock).send(OWNER_QUESTION, QUESTION)

    written = reply.json()
    block = head_text(cli_chat, written["conversation"]["path"])
    assert (reply.status_code, written["status"], all(part in block for part in says), any(text in block for text in never)) == (
        200, "failed", True, False)
    assert str(cli_chat.project) not in block
