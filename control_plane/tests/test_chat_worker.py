"""The chat worker harness web starts, `python -I -m harness_control_plane.chat.worker <state> <chat folder>`: as a process, it
starts only on the owner's Claude login and only while the chat is on; on an event loop of the test, the queue it serves."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from control_plane.tests.control_plane_runs import stop_in_session, wait_until
from harness_control_plane.models import FrozenModel

WORKER = [sys.executable, "-I", "-m", "harness_control_plane.chat.worker"]
EXIT_SECONDS = 10  # a refusal is printed before anything else is done
ALIVE_SECONDS = 6  # the first heartbeat is written as the loop starts; the rest is a slow start
REFUSED_EXIT = 2
SETTINGS_FILE = "harness-web.json"
HEARTBEAT = Path("control-pane") / "chat" / "worker.alive"


class WorkerPlace(FrozenModel):
    """A home of the worker's own, the project's state folder and the chat's Claude folder, each in the test's folder."""

    home: Path
    state: Path
    chat_claude: Path

    def heartbeat(self) -> Path:
        return self.state / HEARTBEAT

    def environ(self, added: dict[str, str]) -> dict[str, str]:
        """What harness web's `env -i` passes, and what a case adds to it."""
        return {"PATH": os.environ["PATH"], "HOME": str(self.home), "LANG": "C.UTF-8", "CLAUDE_CONFIG_DIR": str(self.chat_claude), **added}


@pytest.fixture
def place(tmp_path: Path) -> WorkerPlace:
    found = WorkerPlace(home=tmp_path / "home", state=tmp_path / "project" / ".harness" / "state",
                        chat_claude=tmp_path / "project" / ".harness" / "chat-claude")
    for folder in (found.home, found.state, found.chat_claude):
        folder.mkdir(parents=True)
    return found


def chat_turned_on(place: WorkerPlace) -> None:
    (place.state / SETTINGS_FILE).write_text(json.dumps({"chat": "on"}) + "\n")


class Finished(FrozenModel):
    exit_code: int
    stdout: str
    stderr: str


def worker_command(place: WorkerPlace) -> list[str]:
    return [*WORKER, str(place.state), str(place.chat_claude)]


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
    chat_turned_on(place)

    finished = run_worker(place, planted(place))

    assert (finished.exit_code, named in finished.stderr, fix in finished.stderr, place.heartbeat().exists()) == (
        REFUSED_EXIT, True, True, False), finished


def test_chat_worker__when_the_chat_is_off__then_it_exits_naming_the_line_and_the_settings_file_without_a_heartbeat(place):
    finished = run_worker(place, {})

    settings_file = place.state / SETTINGS_FILE
    assert (finished.exit_code, '"chat": "on"' in finished.stdout, str(settings_file) in finished.stdout,
            place.heartbeat().exists()) == (0, True, True, False), finished


def test_chat_worker__when_the_chat_is_on_and_only_the_login_is_there__then_it_beats_a_heartbeat_holding_its_pid(place):
    chat_turned_on(place)
    process = subprocess.Popen(worker_command(place), env=place.environ({}), stdin=subprocess.DEVNULL, start_new_session=True)
    try:
        wait_until(place.heartbeat().exists, ALIVE_SECONDS, "the worker's first heartbeat")
        beat = place.heartbeat().read_text()
    finally:
        stop_in_session(process)

    assert beat == str(process.pid)
