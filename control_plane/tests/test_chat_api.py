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
    ScriptedAgent,
    ScriptedConverseRunner,
    chat_app,
    chat_page,
    commit_conversation,
    commit_memory_file,
    memory_head,
    turn_on,
)
from control_plane.tests.control_plane_runs import MEMORY_FILES, MEMORY_FOLDER, PUBLIC_PORT, ROADMAP, memory_locations
from control_plane.tests.loop_runs import eventually, in_own_loop
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES, OWNER_QUESTION, VERDICT_ON
from control_plane.tests.owner_runs import HOLD_SECONDS, MovableClock, attempt_results, owner_key_set, owner_project  # noqa: F401 - a fixture registers by being imported
from harness_control_plane.chat.host_worker_agent import HostWorkerAgent
from harness_control_plane.chat.queue import CHAT_FOLDER
from harness_control_plane.layout import ProjectLocations
from harness_control_plane.memory.reader import CachedIndexReader
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.attempts import AttemptLog
from harness_control_plane.owner.forms import ChatForm
from harness_control_plane.owner.keys import KEY_NAME
from harness_control_plane.services.chat import ChatService
from harness_control_plane.services.chat_port import ChatOutcome
from harness_control_plane.services.owner_port import CliResult
from harness_control_plane.settings import WebSettings
from kit.tests.helm_kit_runs import EXECUTABLE_MODE, make_repo

pytestmark = pytest.mark.usefixtures("owner_key_set")

CHAT_ON_LINE = '"chat": "on"'  # written out, so a changed line in the code goes red here
A_FEATURE = ROADMAP["features"][0]["id"]  # a task the memory holds, of a kind the chat does not take


@pytest.mark.parametrize("record_id", [OWNER_QUESTION, None], ids=["the read for a record", "the bare read, no record bound"])
def test_chat_read__when_the_chat_is_off__then_it_names_the_line_to_add_and_the_settings_file_harness_web_reads(owner_project, record_id):
    clock = MovableClock()
    agent = ScriptedAgent()

    reply = chat_page(chat_app(owner_project, agent, clock=clock), clock).read(record_id)

    settings_file = str((owner_project.state_dir / "harness-web.json").resolve())
    assert (reply.status_code, reply.json()) == (200, {"chat": "off", "turn_on": CHAT_ON_LINE, "settings_file": settings_file})


def a_chat_variable(locations: ProjectLocations, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HARNESS_WEB_CHAT", "on")


def a_moved_settings_file(locations: ProjectLocations, monkeypatch: pytest.MonkeyPatch) -> None:
    """The pane's other settings may live elsewhere; the worker on the host is never told where."""
    moved = locations.workspace_root / "pane-settings.json"
    moved.write_text(json.dumps({"chat": "on"}) + "\n")
    monkeypatch.setenv("HARNESS_WEB_SETTINGS_FILE", str(moved))


@pytest.mark.parametrize("said_elsewhere", [a_chat_variable, a_moved_settings_file],
                         ids=["a HARNESS_WEB_CHAT variable", "a moved settings file that says on"])
def test_chat_read__when_chat_on_is_said_anywhere_but_the_state_folder_s_settings_file__then_the_chat_stays_off(
    owner_project, monkeypatch, said_elsewhere: Callable[[ProjectLocations, pytest.MonkeyPatch], None]
):
    said_elsewhere(owner_project, monkeypatch)
    clock = MovableClock()

    reply = chat_page(chat_app(owner_project, ScriptedAgent(), clock=clock), clock).read(OWNER_QUESTION)

    assert (reply.status_code, reply.json()["chat"]) == (200, "off")


@pytest.mark.parametrize("record_id", [VERDICT_ON, None], ids=["a decision", "the bare read, no record bound"])
def test_chat_read__when_the_chat_is_on__then_it_answers_for_a_decision_or_no_record_with_the_worker_s_state(owner_project, record_id):
    turn_on(owner_project)
    clock = MovableClock()

    reply = chat_page(chat_app(owner_project, ScriptedAgent(alive=False), clock=clock), clock).read(record_id)

    assert (reply.status_code, reply.json()) == (200, {"chat": "on", "record_id": record_id, "worker": "missing", "conversation": None})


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

    reply = chat_page(chat_app(owner_project, HostWorkerAgent(heartbeat.parent), clock=clock), clock).read(None)

    assert (reply.status_code, reply.json()["worker"]) == (200, worker)


@pytest.fixture
def owner_project_with_a_feature(tmp_path: Path, git_environ: dict[str, str]) -> ProjectLocations:
    """The owner's memory with a roadmap beside it, so it holds a record of a kind the chat does not take."""
    workspace = tmp_path / "project"
    return memory_locations(workspace, make_repo(workspace / MEMORY_FOLDER, git_environ, OWNER_MEMORY_FILES | MEMORY_FILES))


@pytest.mark.parametrize("record_id", [UNKNOWN_RECORD, A_FEATURE], ids=["an id in no memory", "a feature the memory holds"])
def test_chat_read__when_the_record_is_none_the_chat_takes__then_it_is_not_found(owner_project_with_a_feature, record_id):
    turn_on(owner_project_with_a_feature)
    clock = MovableClock()

    reply = chat_page(chat_app(owner_project_with_a_feature, ScriptedAgent(), clock=clock), clock).read(record_id)

    assert (reply.status_code, reply.json()) == (404, NOT_FOUND)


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

    reply = page.send(OWNER_QUESTION, QUESTION, new=True, **changed)

    assert (reply.status_code, reply.json().get("reason")) == (403, reason)
    assert (agent.turns, runner.calls, memory_head(owner_project, git_environ)) == ([], [], head)
    assert attempt_results(owner_project)[lines_before:] == [f"refused: {reason}"]


def test_chat_turn__when_the_chat_is_off__then_it_is_refused_naming_the_line_and_the_file_and_no_session_starts(owner_project, git_environ):
    clock, agent, runner = MovableClock(), ScriptedAgent(), ScriptedConverseRunner()
    page = chat_page(chat_app(owner_project, agent, runner, clock), clock)
    head, lines_before = memory_head(owner_project, git_environ), len(attempt_results(owner_project))

    reply = page.send(OWNER_QUESTION, QUESTION, new=True)

    detail = reply.json().get("detail", "")
    settings_file = str((owner_project.state_dir / "harness-web.json").resolve())
    assert (reply.status_code, reply.json().get("reason"), CHAT_ON_LINE in detail, settings_file in detail) == (409, "chat off", True, True)
    assert (agent.turns, runner.calls, memory_head(owner_project, git_environ)) == ([], [], head)
    assert attempt_results(owner_project)[lines_before:] == ["refused: chat off"]


def test_chat_turn__when_the_chat_is_on__then_the_session_s_answer_goes_to_harness_owner_converse_as_one_block_under_its_digest(owner_project):
    turn_on(owner_project)
    clock, agent, runner = MovableClock(), ScriptedAgent(), ScriptedConverseRunner()

    reply = chat_page(chat_app(owner_project, agent, runner, clock), clock).send(OWNER_QUESTION, QUESTION, new=True)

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

    reply = chat_page(chat_app(owner_project, agent, runner, clock), clock).send(OWNER_QUESTION, text, new=True)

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


def test_chat__when_the_record_has_conversations_in_head__then_the_read_shows_the_newest_and_the_next_turn_carries_it(
    owner_project, git_environ
):
    turn_on(owner_project)
    commit_conversation(owner_project, git_environ, OWNER_QUESTION, "20261214T090000Z", "an older conversation\n")
    commit_conversation(owner_project, git_environ, OWNER_QUESTION, EARLIER_STAMP, EARLIER_CONVERSATION)
    commit_memory_file(owner_project, git_environ, f"conversations/{OWNER_QUESTION}/thread.jsonl", "{}\n", "a comment")  # last by name, and no chat
    clock, agent, runner = MovableClock(), ScriptedAgent(), ScriptedConverseRunner()
    page = chat_page(chat_app(owner_project, agent, runner, clock), clock)

    shown = page.read(OWNER_QUESTION).json()["conversation"]
    page.send(OWNER_QUESTION, FOLLOW_UP)

    assert shown == {"path": f"conversations/{OWNER_QUESTION}/{EARLIER_STAMP}.md", "size_bytes": len(EARLIER_CONVERSATION.encode("utf-8")),
                     "messages": EARLIER_MESSAGES}
    assert [turn.conversation_text for turn in agent.turns] == [EARLIER_CONVERSATION]
    assert [(seen.call.new, seen.call.title) for seen in runner.calls] == [(False, "")]  # a follow-up: neither --new nor --title


def test_chat__when_a_conversation_file_is_on_disk_but_not_in_head__then_it_is_neither_shown_nor_continued(owner_project):
    turn_on(owner_project)
    uncommitted = owner_project.memory_dir / "conversations" / OWNER_QUESTION / f"{EARLIER_STAMP}.md"
    uncommitted.parent.mkdir(parents=True)
    uncommitted.write_text(EARLIER_CONVERSATION)
    clock, agent, runner = MovableClock(), ScriptedAgent(), ScriptedConverseRunner()
    page = chat_page(chat_app(owner_project, agent, runner, clock), clock)

    shown = page.read(OWNER_QUESTION).json()["conversation"]
    continued = page.send(OWNER_QUESTION, FOLLOW_UP)

    assert (shown, continued.status_code, continued.json().get("reason"), agent.turns, runner.calls) == (None, 400, "form", [], [])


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

    page = chat_page(chat_app(owner_project, ScriptedAgent(), clock=clock), clock)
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
    commit_conversation(owner_project, git_environ, OWNER_QUESTION, EARLIER_STAMP, spaced_text_of(size))
    clock, agent, runner = MovableClock(), ScriptedAgent(), ScriptedConverseRunner()

    reply = chat_page(chat_app(owner_project, agent, runner, clock), clock).send(OWNER_QUESTION, FOLLOW_UP)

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
        first = first_tab.submit(page.send, OWNER_QUESTION, QUESTION, True)
        assert running.wait(HOLD_SECONDS)
        second = page.send(OWNER_QUESTION, SECOND_TAB, new=True)
        agent.release.set()
        runner.release.set()
        first_reply = first.result(HOLD_SECONDS)

    assert (second.status_code, second.json().get("reason"), first_reply.status_code) == (409, "turn running", 200)
    assert ([turn.owner_text for turn in agent.turns], [seen.call.turn_id for seen in runner.calls],
            attempt_results(owner_project)[lines_before:]) == (
        [QUESTION], [first_reply.json()["turn_id"]], ["refused: turn running", "written: answered"])


EMAIL = "mira.example@example.test"  # invented
TOKEN = "sk-a1b2c3d4e5f6g7h8"  # a key's shape, invented
PHONE = "+380 44 123 4567"  # invented
RECORD_FILE = "inbox/helm/{record_id}.md"  # where an owner question's file sits in memory


class Planted(FrozenModel):
    """Where a case puts its secret: the owner's words, the session's reply, a conversation memory already holds, or the record."""

    words: str
    reply: str = ANSWER
    new: bool = True
    in_memory: str | None = None
    in_record: str | None = None


@pytest.mark.parametrize(("planted", "secret", "label"), [
    pytest.param(Planted(words=f"{QUESTION}\nWrite to {EMAIL} about it."), EMAIL, "[email]", id="an address in the owner's words"),
    pytest.param(Planted(words=QUESTION, reply=f"Use {TOKEN} for that."), TOKEN, "[token]", id="a key in the session's reply"),
    pytest.param(Planted(words=f"Call {PHONE} about it"), PHONE, "[phone]", id="a phone number in the words that name the conversation"),
    pytest.param(Planted(words=FOLLOW_UP, new=False, in_memory=f"Earlier: write to {EMAIL}.\n"), EMAIL, "[email]",
                 id="an address in the conversation memory holds"),
    pytest.param(Planted(words=QUESTION, in_record=f"Write to {EMAIL} about it.\n"), EMAIL, "[email]", id="an address in the record"),
])
def test_chat_turn__when_text_holds_what_the_scrubber_replaces__then_no_copy_reaches_the_session_or_harness_owner_converse(
    owner_project, git_environ, planted, secret, label
):
    turn_on(owner_project)
    if planted.in_memory is not None:
        commit_conversation(owner_project, git_environ, OWNER_QUESTION, EARLIER_STAMP, planted.in_memory)
    if planted.in_record is not None:
        record_file = RECORD_FILE.format(record_id=OWNER_QUESTION)
        held = (owner_project.memory_dir / record_file).read_text(encoding="utf-8")
        commit_memory_file(owner_project, git_environ, record_file, held + planted.in_record, f"{OWNER_QUESTION} with a secret")
    clock, runner = MovableClock(), ScriptedConverseRunner()
    agent = ScriptedAgent(outcome=ChatOutcome(status="answered", text=planted.reply))

    chat_page(chat_app(owner_project, agent, runner, clock), clock).send(OWNER_QUESTION, planted.words, new=planted.new)

    (turn,), (sent,) = agent.turns, runner.calls
    crossed = [turn.record_text, turn.conversation_text, turn.owner_text, sent.call.title, sent.body.decode("utf-8")]
    assert (any(secret in text for text in crossed), any(label in text for text in crossed)) == (False, True)


TURN_ROUTE = f"/api/owner/chat/{OWNER_QUESTION}/turns"
# A git first on PATH whose reads of a tree wait while the hold file exists, then run the real git.
HELD_LS_TREE_GIT = '#!/bin/sh\nif [ "$3" = ls-tree ]; then while [ -e {hold} ]; do sleep 0.05; done; fi\nexec {real_git} "$@"\n'


def test_chat_turn__when_it_is_cancelled_after_its_result_is_logged__then_it_leaves_exactly_one_attempts_line(
    owner_project, tmp_path, monkeypatch
):
    turn_on(owner_project)
    hold = tmp_path / "hold-reads-of-head"
    real_git = shutil.which("git")
    assert real_git is not None, "git is not on this machine's PATH"
    shim = tmp_path / "shim" / "git"
    shim.parent.mkdir()
    shim.write_text(HELD_LS_TREE_GIT.format(hold=shlex.quote(str(hold)), real_git=shlex.quote(real_git)))
    shim.chmod(EXECUTABLE_MODE)
    monkeypatch.setenv("PATH", f"{shim.parent}{os.pathsep}{os.environ['PATH']}")
    clock, runner = MovableClock(), ScriptedConverseRunner(held=True)
    settings = WebSettings(project=owner_project, port=PUBLIC_PORT, refresh_seconds=0)
    lines_before = len(attempt_results(owner_project))

    async def scenario() -> None:
        chat = ChatService(agent=ScriptedAgent(), runner=runner, reader=await CachedIndexReader.open(settings, clock),
                           log=AttemptLog(owner_project.state_dir, clock), settings=settings, clock=clock)
        turning = asyncio.create_task(chat.turn(TURN_ROUTE, OWNER_QUESTION, ChatForm(text=QUESTION, new=True)))
        assert await asyncio.to_thread(runner.write_started.wait, HOLD_SECONDS)
        hold.touch()  # the read of HEAD after the result line now waits, so the cancel lands after the line is logged
        runner.release.set()
        await eventually(lambda: len(attempt_results(owner_project)) > lines_before, HOLD_SECONDS, "the turn's result line")
        turning.cancel()
        hold.unlink()
        with contextlib.suppress(asyncio.CancelledError):
            await turning

    in_own_loop(scenario())

    assert attempt_results(owner_project)[lines_before:] == ["written: answered"]


REFUSED_WRITE = CliResult(status="refused", reason="the memory is busy with another write")
MOST_ATTEMPTS = 3  # written out, so a changed retry count in the code goes red here


def test_chat_turn__when_every_write_is_refused__then_it_is_tried_at_most_three_times_under_one_turn_id_and_one_block(owner_project):
    turn_on(owner_project)
    clock, runner = MovableClock(), ScriptedConverseRunner(answer=REFUSED_WRITE)

    reply = chat_page(chat_app(owner_project, ScriptedAgent(), runner, clock), clock).send(OWNER_QUESTION, QUESTION, new=True)

    tried = (len(runner.calls), len({seen.call.turn_id for seen in runner.calls}), len({seen.body for seen in runner.calls}))
    assert (reply.status_code, reply.json().get("reason"), tried) == (502, "not written", (MOST_ATTEMPTS, 1, 1))
