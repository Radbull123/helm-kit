"""The owner's chat API through the real app, over a real memory, on the owner host, with a scripted session agent and, from the
turn's tasks on, a scripted `harness owner converse`: the pane's own rules about what it answers, refuses and sends."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import shlex
import shutil
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from control_plane.tests.chat_runs import (
    ANSWER,
    EARLIER_CONVERSATION,
    EARLIER_MESSAGES,
    EARLIER_STAMP,
    FOLLOW_UP,
    NOT_FOUND,
    QUESTION,
    UNKNOWN_RECORD,
    ChatPage,
    ScriptedAgent,
    ScriptedConverseRunner,
    chat_app,
    chat_page,
    commit_conversation,
    commit_memory_file,
    memory_head,
    turn_on,
)
from control_plane.tests.control_plane_runs import MEMORY_FILES, MEMORY_FOLDER, PUBLIC_PORT, ROADMAP, memory_locations, wait_until
from control_plane.tests.loop_runs import eventually, in_own_loop
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES, OWNER_QUESTION, VERDICT_ON
from control_plane.tests.owner_runs import HOLD_SECONDS, MovableClock, attempt_results, log_in, owner_key_set, owner_project  # noqa: F401 - a fixture registers by being imported
from harness_control_plane.chat.host_worker_agent import HostWorkerAgent
from harness_control_plane.chat.queue import CHAT_FOLDER
from harness_control_plane.layout import ProjectLocations
from harness_control_plane.memory.reader import CachedIndexReader
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.attempts import AttemptLog
from harness_control_plane.owner.forms import ChatForm
from harness_control_plane.owner.keys import KEY_NAME
from harness_control_plane.owner.sessions import LOGIN_MAX_SECONDS, OwnerSession
from harness_control_plane.services.chat import ChatService
from harness_control_plane.services.chat_port import ChatOutcome
from harness_control_plane.services.owner_port import CliResult
from harness_control_plane.settings import WebSettings
from kit.tests.helm_kit_runs import EXECUTABLE_MODE, make_repo

pytestmark = pytest.mark.usefixtures("owner_key_set")

A_FEATURE = ROADMAP["features"][0]["id"]  # a task the memory holds, of a kind the chat does not take


@pytest.mark.parametrize("record_id", [VERDICT_ON, None], ids=["a decision", "the bare read, no record bound"])
def test_chat_read__when_no_chat_is_open__then_it_answers_for_a_decision_or_no_record_with_the_worker_s_state(owner_project, record_id):
    turn_on(owner_project)
    clock = MovableClock()

    reply = chat_page(chat_app(owner_project, ScriptedAgent(worker_id=None), clock=clock), clock, start=None).read(record_id)

    assert (reply.status_code, reply.json()) == (200, {"open": False, "record_id": record_id, "worker": "missing", "conversation": None})


@pytest.mark.parametrize(("age_seconds", "worker"), [(14, "alive"), (16, "missing")], ids=["14 s old", "16 s old"])
def test_chat_read__when_the_worker_s_heartbeat_is_older_than_the_api_s_probe__then_it_reads_alive_up_to_15_seconds_and_missing_past_them(
    owner_project, age_seconds, worker
):
    turn_on(owner_project)
    heartbeat = owner_project.state_dir / CHAT_FOLDER / "worker.alive"
    heartbeat.parent.mkdir(parents=True)
    heartbeat.write_text("4242")
    beat_at = time.time() - age_seconds
    os.utime(heartbeat, (beat_at, beat_at))
    clock = MovableClock()

    reply = chat_page(chat_app(owner_project, HostWorkerAgent(heartbeat.parent), clock=clock), clock, start=None).read(None)

    assert (reply.status_code, reply.json()["worker"]) == (200, worker)


@pytest.fixture
def owner_project_with_a_feature(tmp_path: Path, git_environ: dict[str, str]) -> ProjectLocations:
    """The owner's memory with a roadmap beside it, so it holds a record of a kind the chat does not take."""
    workspace = tmp_path / "project"
    return memory_locations(workspace, make_repo(workspace / MEMORY_FOLDER, git_environ, OWNER_MEMORY_FILES | MEMORY_FILES))


@pytest.mark.parametrize("record_id", [UNKNOWN_RECORD, A_FEATURE], ids=["an id in no memory", "a feature the memory holds"])
def test_chat__when_the_record_is_none_the_chat_takes__then_the_read_start_and_finish_do_not_find_it(owner_project_with_a_feature, record_id):
    turn_on(owner_project_with_a_feature)
    clock = MovableClock()

    page = chat_page(chat_app(owner_project_with_a_feature, ScriptedAgent(), clock=clock), clock, start=None)

    replies = [page.read(record_id), page.press("start", record_id), page.press("finish", record_id)]

    assert [(reply.status_code, reply.json()) for reply in replies] == [(404, NOT_FOUND)] * 3


LOOPBACK_HOST = f"127.0.0.1:{PUBLIC_PORT}"  # a host the API serves but the owner does not
FOREIGN_ORIGIN = "http://evil.test"
ANOTHER_PAGES_TOKEN = "0" * 64


@pytest.mark.parametrize(("changed", "reason"), [
    pytest.param({"headers": {"Host": LOOPBACK_HOST}}, "host", id="another host"),
    pytest.param({"headers": {"Origin": FOREIGN_ORIGIN}}, "origin", id="another origin"),
    pytest.param({"headers": {"Cookie": ""}}, "session", id="no login"),
    pytest.param({"csrf": ANOTHER_PAGES_TOKEN}, "csrf", id="another page's token"),
])
def test_chat_turn__when_the_owner_gate_refuses_it__then_no_session_runs_nothing_is_written_and_one_attempts_line_is_left(
    owner_project, git_environ, changed, reason
):
    turn_on(owner_project)
    clock, agent, runner = MovableClock(), ScriptedAgent(), ScriptedConverseRunner()
    page = chat_page(chat_app(owner_project, agent, runner, clock), clock)
    head, lines_before = memory_head(owner_project, git_environ), len(attempt_results(owner_project))

    reply = page.send(OWNER_QUESTION, QUESTION, **changed)

    assert (reply.status_code, reply.json().get("reason")) == (403, reason)
    assert (agent.turns, runner.calls, memory_head(owner_project, git_environ)) == ([], [], head)
    assert attempt_results(owner_project)[lines_before:] == [f"refused: {reason}"]


@pytest.mark.parametrize("button", ["start", "finish"])
def test_chat_start_and_finish__when_the_owner_gate_refuses_them__then_the_chat_stays_as_it_was(owner_project, button):
    clock = MovableClock()
    page = chat_page(chat_app(owner_project, ScriptedAgent(), clock=clock), clock, start=OWNER_QUESTION if button == "finish" else None)
    before = page.read(OWNER_QUESTION).json()

    reply = page.press(button, csrf=ANOTHER_PAGES_TOKEN)

    assert (reply.status_code, reply.json().get("reason"), page.read(OWNER_QUESTION).json()) == (403, "csrf", before)


def test_chat_start__when_no_worker_runs__then_it_is_refused_naming_harness_web_and_the_chat_is_not_open(owner_project):
    clock = MovableClock()
    page = chat_page(chat_app(owner_project, ScriptedAgent(worker_id=None), clock=clock), clock, start=None)

    reply = page.press("start")

    assert (reply.status_code, reply.json().get("reason"), "harness web" in reply.json().get("detail", ""), page.read(OWNER_QUESTION).json()["open"]) == (
        503, "chat worker", True, False)


@pytest.mark.parametrize("record_id", [OWNER_QUESTION, VERDICT_ON], ids=["on the same record", "on another record"])
def test_chat_start__when_a_chat_is_already_open__then_it_changes_nothing_and_answers_with_that_chat(owner_project, git_environ, record_id):
    clock = MovableClock()
    page = chat_page(chat_app(owner_project, ScriptedAgent(), clock=clock), clock)
    commit_conversation(owner_project, git_environ, OWNER_QUESTION, EARLIER_STAMP, EARLIER_CONVERSATION)  # after Start, so it is this chat's own

    reply = page.press("start", record_id).json()

    assert (reply["open"], reply["record_id"], reply["conversation"]["messages"], attempt_results(owner_project).count("started")) == (
        True, OWNER_QUESTION, EARLIER_MESSAGES, 1)


def never_started(page: ChatPage, agent: ScriptedAgent, clock: MovableClock) -> ChatPage:
    return page


def finished(page: ChatPage, agent: ScriptedAgent, clock: MovableClock) -> ChatPage:
    page.press("start")
    page.press("finish")
    return page


def after_the_login_ended(page: ChatPage, agent: ScriptedAgent, clock: MovableClock) -> ChatPage:
    page.press("start")
    clock.advance(LOGIN_MAX_SECONDS)
    return ChatPage(client=page.client, login=log_in(page.client, clock.now))


def another_worker(page: ChatPage, agent: ScriptedAgent, clock: MovableClock) -> ChatPage:
    page.press("start")
    agent.worker_id = "4343"
    return page


def another_record(page: ChatPage, agent: ScriptedAgent, clock: MovableClock) -> ChatPage:
    page.press("start", VERDICT_ON)
    return page


@pytest.mark.parametrize("left", [never_started, finished, after_the_login_ended, another_worker, another_record])
def test_chat_turn__when_no_chat_is_open_on_its_record__then_it_is_refused_and_reaches_no_session(
    owner_project, left: Callable[[ChatPage, ScriptedAgent, MovableClock], ChatPage]
):
    clock, agent, runner = MovableClock(), ScriptedAgent(), ScriptedConverseRunner()
    page = left(chat_page(chat_app(owner_project, agent, runner, clock), clock, start=None), agent, clock)

    reply = page.send(OWNER_QUESTION, QUESTION)

    assert (reply.status_code, reply.json().get("reason"), reply.json().get("detail"), agent.turns, runner.calls) == (
        409, "chat not open", "the chat is not open; press Start to open one", [], [])
    assert attempt_results(owner_project)[-1] == "refused: chat not open"


def test_chat_turn__when_a_chat_is_open__then_the_session_s_answer_goes_to_harness_owner_converse_as_one_block_under_its_digest(owner_project):
    turn_on(owner_project)
    clock, agent, runner = MovableClock(), ScriptedAgent(), ScriptedConverseRunner()

    reply = chat_page(chat_app(owner_project, agent, runner, clock), clock).send(OWNER_QUESTION, QUESTION)

    (sent,) = runner.calls
    block = sent.body.decode("utf-8")
    assert (reply.status_code, reply.json()["status"], reply.json()["turn_id"]) == (200, "answered", sent.call.turn_id)
    assert (sent.call.record_id, sent.call.new, sent.call.title, sent.call.body_sha256) == (
        OWNER_QUESTION, True, QUESTION, hashlib.sha256(sent.body).hexdigest())
    assert (block.startswith(f"<!-- turn {sent.call.turn_id} -->\n"), QUESTION in block, ANSWER in block) == (True, True, True)
    assert [turn.owner_text for turn in agent.turns] == [QUESTION]


LONE_SURROGATE = "\ud83d"  # half of a pair: no text, and render_block could not encode it


@pytest.mark.parametrize("text", [" \n\t ", LONE_SURROGATE], ids=["only blank words", "a lone surrogate"])
def test_chat_turn__when_its_words_are_not_text_it_can_write__then_it_is_refused_as_a_form_and_no_session_starts(owner_project, text):
    turn_on(owner_project)
    clock, agent, runner = MovableClock(), ScriptedAgent(), ScriptedConverseRunner()

    reply = chat_page(chat_app(owner_project, agent, runner, clock), clock).send(OWNER_QUESTION, text)

    assert (reply.status_code, reply.json().get("reason"), agent.turns, runner.calls) == (400, "form", [], [])


def test_chat_turn__when_its_form_holds_a_field_a_turn_does_not_take__then_it_is_refused_as_a_form_and_no_session_starts(owner_project):
    turn_on(owner_project)
    clock, agent, runner = MovableClock(), ScriptedAgent(), ScriptedConverseRunner()

    reply = chat_page(chat_app(owner_project, agent, runner, clock), clock).send(OWNER_QUESTION, QUESTION, extra_fields={"confirm": "1"})

    assert (reply.status_code, reply.json().get("reason"), agent.turns, runner.calls) == (400, "form", [], [])


# A git first on PATH that notes each command, marks the server's variables it got and a missing HOME, then runs the real git.
NOTING_GIT = """#!/bin/sh
[ -n "$HOME" ] || no_home=" no-home"
echo "$3${{{key}:+ key}}${{SOME_SERVER_VARIABLE:+ variable}}$no_home" >> {calls}
exec {real_git} "$@"
"""


def test_chat_read__when_the_record_has_conversations_in_head_and_no_chat_is_open__then_it_shows_the_newest(
    owner_project, git_environ
):
    turn_on(owner_project)
    commit_conversation(owner_project, git_environ, OWNER_QUESTION, "20261214T090000Z", "an older conversation\n")
    commit_conversation(owner_project, git_environ, OWNER_QUESTION, EARLIER_STAMP, EARLIER_CONVERSATION)
    commit_memory_file(owner_project, git_environ, f"conversations/{OWNER_QUESTION}/thread.jsonl", "{}\n", "a comment")  # last by name, and no chat
    clock = MovableClock()

    shown = chat_page(chat_app(owner_project, ScriptedAgent(), clock=clock), clock, start=None).read(OWNER_QUESTION).json()["conversation"]

    assert shown == {"path": f"conversations/{OWNER_QUESTION}/{EARLIER_STAMP}.md", "size_bytes": len(EARLIER_CONVERSATION.encode("utf-8")),
                     "messages": EARLIER_MESSAGES}


def test_chat__when_a_conversation_file_is_on_disk_but_not_in_head__then_it_is_neither_shown_nor_continued(owner_project):
    turn_on(owner_project)
    clock, agent, runner = MovableClock(), ScriptedAgent(), ScriptedConverseRunner()
    page = chat_page(chat_app(owner_project, agent, runner, clock), clock)
    uncommitted = owner_project.memory_dir / "conversations" / OWNER_QUESTION / f"{EARLIER_STAMP}.md"
    uncommitted.parent.mkdir(parents=True)
    uncommitted.write_text(EARLIER_CONVERSATION)

    shown = page.read(OWNER_QUESTION).json()["conversation"]
    page.send(OWNER_QUESTION, FOLLOW_UP)

    assert (shown, [turn.conversation_text for turn in agent.turns], [seen.call.new for seen in runner.calls]) == (None, [""], [True])


def test_memory_reads__when_the_server_holds_variables_of_its_own__then_the_git_that_reads_the_memory_gets_none_of_them(
    owner_project, git_environ, tmp_path, monkeypatch
):
    turn_on(owner_project)
    commit_memory_file(owner_project, git_environ, f"modules/{ROADMAP['module']}/roadmap.json", json.dumps(ROADMAP), "a task")
    commit_conversation(owner_project, git_environ, OWNER_QUESTION, EARLIER_STAMP, EARLIER_CONVERSATION)
    calls = tmp_path / "git-calls"
    real_git = shutil.which("git")
    assert real_git is not None, "git is not on this machine's PATH"
    shim = tmp_path / "shim" / "git"
    shim.parent.mkdir()
    shim.write_text(NOTING_GIT.format(key=KEY_NAME, calls=shlex.quote(str(calls)), real_git=shlex.quote(real_git)))
    shim.chmod(EXECUTABLE_MODE)
    monkeypatch.setenv("PATH", f"{shim.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("SOME_SERVER_VARIABLE", "from the server's environment")
    clock = MovableClock()

    page = chat_page(chat_app(owner_project, ScriptedAgent(), clock=clock), clock, start=None)
    task, conversation = page.client.get(f"/api/tasks/{A_FEATURE}").json(), page.read(OWNER_QUESTION).json()["conversation"]

    noted = calls.read_text().splitlines() if calls.exists() else []
    assert (task["created_source"], conversation["messages"]) == ("git", EARLIER_MESSAGES)
    assert (bool(noted), [call for call in noted if " " in call]) == (True, [])


CONVERSATION_LIMIT, BLOCK_LIMIT = 262_144, 65_536  # written out, so a changed constant in the code goes red here


def spaced_text_of(size: int) -> str:
    """Exactly `size` bytes of short lines: one unbroken run makes the scrubber's email rule quadratic."""
    return ("x\n" * size)[:size]


@pytest.mark.parametrize(("size", "expected"), [
    pytest.param(CONVERSATION_LIMIT - BLOCK_LIMIT, (200, None, 1, 1), id="a whole block's room left"),
    pytest.param(CONVERSATION_LIMIT - BLOCK_LIMIT + 1, (409, "conversation full", 0, 0), id="one byte less room than a block"),
])
def test_chat_turn__when_a_block_could_take_the_conversation_past_262144_bytes__then_it_is_refused_before_any_session(
    owner_project, git_environ, size, expected
):
    turn_on(owner_project)
    clock, agent, runner = MovableClock(), ScriptedAgent(), ScriptedConverseRunner()
    page = chat_page(chat_app(owner_project, agent, runner, clock), clock)
    commit_conversation(owner_project, git_environ, OWNER_QUESTION, EARLIER_STAMP, spaced_text_of(size))  # after Start, so it is this chat's own

    reply = page.send(OWNER_QUESTION, FOLLOW_UP)

    assert (reply.status_code, reply.json().get("reason"), len(agent.turns), len(runner.calls)) == expected


SECOND_TAB = "A second tab asks too."


@pytest.mark.parametrize("held", ["the session", "the memory write"])
def test_chat_turn__when_another_turn_s_session_or_write_still_runs__then_it_is_refused_and_nothing_is_written_for_it(owner_project, held):
    turn_on(owner_project)
    clock = MovableClock()
    agent, runner = ScriptedAgent(held=held == "the session"), ScriptedConverseRunner(held=held == "the memory write")
    page = chat_page(chat_app(owner_project, agent, runner, clock), clock)
    running = agent.started if held == "the session" else runner.write_started
    lines_before = len(attempt_results(owner_project))

    with ThreadPoolExecutor(max_workers=1) as first_tab:
        first = first_tab.submit(page.send, OWNER_QUESTION, QUESTION)
        assert running.wait(HOLD_SECONDS)
        second = page.send(OWNER_QUESTION, SECOND_TAB)
        agent.release.set()
        runner.release.set()
        first_reply = first.result(HOLD_SECONDS)

    assert (second.status_code, second.json().get("reason"), first_reply.status_code) == (409, "turn running", 200)
    assert ([turn.owner_text for turn in agent.turns], [seen.call.turn_id for seen in runner.calls],
            attempt_results(owner_project)[lines_before:]) == (
        [QUESTION], [first_reply.json()["turn_id"]], ["refused: turn running", "written: answered"])


def test_chat_finish__when_the_session_has_answered_and_its_turn_is_being_written__then_the_answer_is_kept_and_finish_waits_for_it(owner_project):
    turn_on(owner_project)
    clock, runner = MovableClock(), ScriptedConverseRunner(held=True)
    page = chat_page(chat_app(owner_project, ScriptedAgent(), runner, clock), clock)

    with ThreadPoolExecutor(max_workers=2) as tabs:
        sending = tabs.submit(page.send, OWNER_QUESTION, QUESTION)
        assert runner.write_started.wait(HOLD_SECONDS)
        finishing = tabs.submit(page.press, "finish")
        wait_until(lambda: attempt_results(owner_project)[-1] == "finished", HOLD_SECONDS, "Finish taken")
        answered_before_the_write = finishing.done()
        runner.release.set()
        turn, finish = sending.result(HOLD_SECONDS).json(), finishing.result(HOLD_SECONDS).json()

    assert (answered_before_the_write, turn["status"], finish["open"]) == (False, "answered", False)
    assert attempt_results(owner_project)[-3:] == ["started", "finished", "written: answered"]


# A git first on PATH whose reads of a tree wait while the hold file exists, and say so in a file beside it, then run the real git.
HELD_LS_TREE_GIT = '#!/bin/sh\nif [ "$3" = ls-tree ]; then while [ -e {hold} ]; do : > {held}; sleep 0.05; done; fi\nexec {real_git} "$@"\n'


class HeldReads(FrozenModel):
    """The two files the held git and its test pass between them."""

    hold: Path
    held: Path


@pytest.fixture
def held_reads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> HeldReads:
    """Reads of HEAD go through the held git; they wait once the test makes the hold file."""
    reads = HeldReads(hold=tmp_path / "hold-reads-of-head", held=tmp_path / "a-read-of-head-waits")
    real_git = shutil.which("git")
    assert real_git is not None, "git is not on this machine's PATH"
    shim = tmp_path / "shim" / "git"
    shim.parent.mkdir()
    shim.write_text(HELD_LS_TREE_GIT.format(hold=shlex.quote(str(reads.hold)), held=shlex.quote(str(reads.held)), real_git=shlex.quote(real_git)))
    shim.chmod(EXECUTABLE_MODE)
    monkeypatch.setenv("PATH", f"{shim.parent}{os.pathsep}{os.environ['PATH']}")
    return reads


def test_chat_turn__when_finish_comes_while_its_conversation_is_read__then_it_is_refused_and_reaches_no_session(owner_project, held_reads):
    clock, agent, runner = MovableClock(), ScriptedAgent(), ScriptedConverseRunner()
    page = chat_page(chat_app(owner_project, agent, runner, clock), clock)
    held_reads.hold.touch()

    with ThreadPoolExecutor(max_workers=2) as tabs:
        try:
            sending = tabs.submit(page.send, OWNER_QUESTION, QUESTION)
            wait_until(held_reads.held.exists, HOLD_SECONDS, "the turn reading its conversation")
            finishing = tabs.submit(page.press, "finish")
            wait_until(lambda: attempt_results(owner_project)[-1] == "finished", HOLD_SECONDS, "Finish taken")
        finally:
            held_reads.hold.unlink()
        turn, finish = sending.result(HOLD_SECONDS), finishing.result(HOLD_SECONDS)

    assert (turn.status_code, turn.json().get("reason"), agent.turns, runner.calls, finish.json()["open"]) == (409, "chat not open", [], [], False)


EMAIL = "mira.example@example.test"  # invented
TOKEN = "sk-a1b2c3d4e5f6g7h8"  # a key's shape, invented
PHONE = "+380 44 123 4567"  # invented
RECORD_FILE = "inbox/helm/{record_id}.md"  # where an owner question's file sits in memory


class Planted(FrozenModel):
    """Where a case puts its secret: the owner's words, the session's reply, a conversation memory already holds, or the record."""

    words: str
    reply: str = ANSWER
    in_memory: str | None = None
    in_record: str | None = None


@pytest.mark.parametrize(("planted", "secret", "label"), [
    pytest.param(Planted(words=f"{QUESTION}\nWrite to {EMAIL} about it."), EMAIL, "[email]", id="an address in the owner's words"),
    pytest.param(Planted(words=QUESTION, reply=f"Use {TOKEN} for that."), TOKEN, "[token]", id="a key in the session's reply"),
    pytest.param(Planted(words=f"Call {PHONE} about it"), PHONE, "[phone]", id="a phone number in the words that name the conversation"),
    pytest.param(Planted(words=FOLLOW_UP, in_memory=f"Earlier: write to {EMAIL}.\n"), EMAIL, "[email]",
                 id="an address in the conversation memory holds"),
    pytest.param(Planted(words=QUESTION, in_record=f"Write to {EMAIL} about it.\n"), EMAIL, "[email]", id="an address in the record"),
])
def test_chat_turn__when_text_holds_what_the_scrubber_replaces__then_no_copy_reaches_the_session_or_harness_owner_converse(
    owner_project, git_environ, planted, secret, label
):
    turn_on(owner_project)
    clock, runner = MovableClock(), ScriptedConverseRunner()
    agent = ScriptedAgent(outcome=ChatOutcome(status="answered", text=planted.reply))
    page = chat_page(chat_app(owner_project, agent, runner, clock), clock)
    if planted.in_memory is not None:  # after Start, so the turn goes on with it
        commit_conversation(owner_project, git_environ, OWNER_QUESTION, EARLIER_STAMP, planted.in_memory)
    if planted.in_record is not None:
        record_file = RECORD_FILE.format(record_id=OWNER_QUESTION)
        held = (owner_project.memory_dir / record_file).read_text(encoding="utf-8")
        commit_memory_file(owner_project, git_environ, record_file, held + planted.in_record, f"{OWNER_QUESTION} with a secret")

    page.send(OWNER_QUESTION, planted.words)

    (turn,), (sent,) = agent.turns, runner.calls
    crossed = [turn.record_text, turn.conversation_text, turn.owner_text, sent.call.title, sent.body.decode("utf-8")]
    assert (any(secret in text for text in crossed), any(label in text for text in crossed)) == (False, True)


CHAT_ROUTE = f"/api/owner/chat/{OWNER_QUESTION}"
A_LOGIN = OwnerSession(session_id="invented-login", created=0.0)


def test_chat_turn__when_it_is_cancelled_after_its_result_is_logged__then_it_leaves_exactly_one_attempts_line(owner_project, held_reads):
    turn_on(owner_project)
    clock, runner = MovableClock(), ScriptedConverseRunner(held=True)
    settings = WebSettings(project=owner_project, port=PUBLIC_PORT, refresh_seconds=0)
    lines_before = len(attempt_results(owner_project))

    async def scenario() -> None:
        chat = ChatService(agent=ScriptedAgent(), runner=runner, reader=await CachedIndexReader.open(settings, clock),
                           log=AttemptLog(owner_project.state_dir, clock), settings=settings, clock=clock)
        await chat.start(f"{CHAT_ROUTE}/start", OWNER_QUESTION, A_LOGIN)
        turning = asyncio.create_task(chat.turn(f"{CHAT_ROUTE}/turns", OWNER_QUESTION, ChatForm(text=QUESTION), A_LOGIN))
        assert await asyncio.to_thread(runner.write_started.wait, HOLD_SECONDS)
        held_reads.hold.touch()  # the read of HEAD after the result line now waits, so the cancel lands after the line is logged
        runner.release.set()
        await eventually(lambda: len(attempt_results(owner_project)) > lines_before + 1, HOLD_SECONDS, "the turn's result line")
        turning.cancel()
        held_reads.hold.unlink()
        with contextlib.suppress(asyncio.CancelledError):
            await turning

    in_own_loop(scenario())

    assert attempt_results(owner_project)[lines_before:] == ["started", "written: answered"]


REFUSED_WRITE = CliResult(status="refused", reason="the memory is busy with another write")
MOST_ATTEMPTS = 3  # written out, so a changed retry count in the code goes red here


def test_chat_turn__when_every_write_is_refused__then_it_is_tried_at_most_three_times_under_one_turn_id_and_one_block(owner_project):
    turn_on(owner_project)
    clock, runner = MovableClock(), ScriptedConverseRunner(answer=REFUSED_WRITE)

    reply = chat_page(chat_app(owner_project, ScriptedAgent(), runner, clock), clock).send(OWNER_QUESTION, QUESTION)

    tried = (len(runner.calls), len({seen.call.turn_id for seen in runner.calls}), len({seen.body for seen in runner.calls}))
    assert (reply.status_code, reply.json().get("reason"), tried) == (502, "not written", (MOST_ATTEMPTS, 1, 1))
