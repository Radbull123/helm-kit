"""The owner's chat API through the real app, over a real memory, on the owner host, with a scripted session agent and, from the
turn's tasks on, a scripted `harness owner converse`: the pane's own rules about what it answers, refuses and sends."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from control_plane.tests.chat_runs import NOT_FOUND, UNKNOWN_RECORD, ScriptedAgent, chat_app, chat_page, turn_on
from control_plane.tests.control_plane_runs import MEMORY_FILES, MEMORY_FOLDER, ROADMAP, memory_locations
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES, OWNER_QUESTION, VERDICT_ON
from control_plane.tests.owner_runs import MovableClock, owner_key_set, owner_project  # noqa: F401 - a fixture registers by being imported
from harness_control_plane.layout import ProjectLocations
from kit.tests.helm_kit_runs import make_repo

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
