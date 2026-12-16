"""Each start of the app builds its launch's parts in its lifespan and drops them at its end: entered through the real uvicorn
command and through an opened and an unopened TestClient."""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Coroutine
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from control_plane.tests.control_plane_runs import (CONTROL_PLANE_SOURCES, HARNESS_SOURCES, LOOPBACK, MAIN_APP, MEMORY_FOLDER, NEVER_DUE_SECONDS,
                                                   PUBLIC_PORT, REPOSITORY_ROOT, START_SECONDS, api_client, control_plane_app, free_ports, wait_until)
from control_plane.tests.loop_runs import SlowCli, eventually, in_own_loop, is_running
from control_plane.tests.owner_runs import PREVIEWED, PREVIEWS, WRITES, attempt_lines
from control_plane.tests.owner_runs import owner_key_set  # noqa: F401 - a fixture registers by being imported
from control_plane.tests.record_memory import RECORD_MEMORY_FILES
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.main import LAUNCH_RUNNING, LaunchSlot, create_app
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.forms import OwnerAction, OwnerForm, VerdictAction
from harness_control_plane.owner.sessions import OwnerSession
from harness_control_plane.owner.tokens import issue_confirm
from harness_control_plane.services.owner_actions import OwnerActions
from harness_control_plane.services.owner_port import CliResult
from harness_control_plane.settings import SETTINGS_FILE_NAME, WebSettings
from kit.tests.helm_kit_runs import git_lines, write_files

STARTUP_FAILED = "Application startup failed"
STARTUP_FAILURE_EXIT = 3  # uvicorn's exit status when the lifespan refuses the start
FORBIDDEN_PROBLEM = {"type": "about:blank", "title": "Forbidden", "status": 403}
API_BASE = f"http://{LOOPBACK}:{PUBLIC_PORT}"
STUB_FOLDER = "stub"  # first on the server's PYTHONPATH, so a package planted there hides the project's own
UNUSABLE_STARTS = [
    pytest.param({}, {}, re.compile(r"^port$", re.MULTILINE), id="no port the browser opens"),
    pytest.param({"HARNESS_WEB_PORT": str(PUBLIC_PORT)}, {f".harness/state/{SETTINGS_FILE_NAME}": "{not json"},
                 re.compile(re.escape(SETTINGS_FILE_NAME)), id="a settings file that is not JSON"),
    pytest.param({"HARNESS_WEB_PORT": str(PUBLIC_PORT)}, {f"{STUB_FOLDER}/harness_core/__init__.py": ""},
                 re.compile(re.escape("harness/src on PYTHONPATH")), id="a harness_core without the harness module"),
]
LIVE_REFRESH_SECONDS = 0.05
LIVE_SECONDS = 5
ROADMAP_FILE = "modules/billing/roadmap.json"
TASK_PATH = "/api/tasks/BIL-901"
STAND_IN_SECONDS = 10.0
# Far longer than a stop that does not wait for the child takes to close the loop; on a machine slower than that, such a stop
# would see the release in time and pass the teardown case.
STOP_MARGIN_SECONDS = 1.0
STAND_IN_WRITE = VerdictAction(kind="verdict", decision_id="D-T-9102", verdict="ok", rec_tag="rec:dd0a9124")


@pytest.mark.parametrize(("chosen", "files", "named"), UNUSABLE_STARTS)
def test_server__when_a_launch_input_cannot_be_used__then_it_refuses_to_start_naming_what_is_wrong(
    project, owner_environ, chosen, files, named
):
    write_files(project, files)
    search_path = [project / STUB_FOLDER, project / CONTROL_PLANE_SOURCES, project / HARNESS_SOURCES]
    environ = {**owner_environ, "PYTHONPATH": os.pathsep.join(map(str, search_path)), **chosen}

    started = subprocess.run([sys.executable, "-m", "uvicorn", MAIN_APP, "--host", LOOPBACK, "--port", str(free_ports(1)[0])],
                             cwd=project, env=environ, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=START_SECONDS)

    assert (started.returncode, STARTUP_FAILED in started.stderr) == (STARTUP_FAILURE_EXIT, True), started.stderr
    assert named.search(started.stderr), started.stderr


def test_app__when_a_request_reaches_it_while_no_launch_runs__then_it_is_refused_as_forbidden_with_the_one_problem_body(memory_project):
    unopened = TestClient(control_plane_app(memory_project), base_url=API_BASE)

    reply = unopened.get("/api/memory")

    assert (reply.status_code, reply.headers["content-type"], reply.json()) == (403, "application/problem+json", FORBIDDEN_PROBLEM)


def test_app__when_a_second_launch_starts_while_one_runs__then_it_is_refused_with_the_first_still_answering(memory_project):
    app = control_plane_app(memory_project)

    with TestClient(app, base_url=API_BASE) as first:
        with pytest.raises(RuntimeError, match=LAUNCH_RUNNING), TestClient(app, base_url=API_BASE):
            pass
        still = first.get("/api/memory")

    assert (still.status_code, still.json()["name"]) == (200, MEMORY_FOLDER)


def test_app__when_its_launch_has_ended__then_a_new_launch_on_the_same_app_answers(memory_project):
    app = control_plane_app(memory_project)
    with TestClient(app, base_url=API_BASE):
        pass

    with TestClient(app, base_url=API_BASE) as restarted:
        reply = restarted.get("/api/memory")

    assert (reply.status_code, reply.json()["name"]) == (200, MEMORY_FOLDER)


def test_memory__when_a_change_is_committed_while_the_app_runs__then_it_is_served_without_a_restart(record_project, git_environ):
    client = api_client(record_project, refresh_seconds=LIVE_REFRESH_SECONDS)
    before = client.get(TASK_PATH).json()["status"]
    (record_project.memory_dir / ROADMAP_FILE).write_text(RECORD_MEMORY_FILES[ROADMAP_FILE].replace("in_progress", "done"))
    git_lines(record_project.memory_dir, git_environ, "commit", "--quiet", "--all", "-m", "BIL-901 done")

    wait_until(lambda: client.get(TASK_PATH).json()["status"] == "done", LIVE_SECONDS, "the committed status served")

    assert before == "in_progress"


def test_app__when_it_stops__then_its_reload_task_is_cancelled(memory_project):
    slot = LaunchSlot()

    with TestClient(control_plane_app(memory_project, slot=slot, refresh_seconds=LIVE_REFRESH_SECONDS), base_url=API_BASE):
        pass

    assert slot.reload_task is not None and (slot.reload_task.done(), slot.reload_task.cancelled()) == (True, True)


def test_app__when_a_launch_without_reloads_follows_one_with_them__then_the_slot_holds_no_reload_task(memory_project):
    slot = LaunchSlot()
    with TestClient(control_plane_app(memory_project, slot=slot, refresh_seconds=LIVE_REFRESH_SECONDS), base_url=API_BASE):
        pass

    with TestClient(control_plane_app(memory_project, slot=slot), base_url=API_BASE):
        running_task = slot.reload_task

    assert running_task is None


async def release_once_stopping(slot: LaunchSlot, slow_cli: SlowCli) -> None:
    """Lets the stand-in end only once the launch has begun to stop: its reload task is cancelled first, so a stop that did not
    wait for the write would already have returned."""
    await eventually(lambda: slot.reload_task is not None and slot.reload_task.done(), STAND_IN_SECONDS, "the launch beginning to stop")
    slow_cli.release()


async def running_write(slot: LaunchSlot, slow_cli: SlowCli) -> asyncio.Task[CliResult]:
    """A write through the gateway the launch holds, returned once its child runs."""
    runner = slot.require().runner
    assert runner is not None
    writing = asyncio.create_task(runner.run(STAND_IN_WRITE, dry_run=False))
    await eventually(lambda: slow_cli.pid() is not None, STAND_IN_SECONDS, "the stand-in writing its pid")
    return writing


async def cancelled_write(slot: LaunchSlot, slow_cli: SlowCli) -> None:
    """A running write cancelled, as a forced stop cancels its request."""
    writing = await running_write(slot, slow_cli)
    writing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await writing


class AtStop(FrozenModel):
    """The stand-in as the stop finds it, read the moment the stop returns and before anything else runs on the loop."""

    child_done: bool
    child_running: bool


def at_stop(slow_cli: SlowCli) -> AtStop:
    pid = slow_cli.pid()
    return AtStop(child_done=slow_cli.is_done(), child_running=pid is not None and is_running(pid))


def stop_gracefully(app: FastAPI, slot: LaunchSlot, slow_cli: SlowCli) -> AtStop:
    async def scenario() -> AtStop:
        async with app.router.lifespan_context(app):
            await cancelled_write(slot, slow_cli)
            releasing = asyncio.create_task(release_once_stopping(slot, slow_cli))
        stopped = at_stop(slow_cli)  # no await between the lifespan's exit and this read
        await releasing
        return stopped

    return in_own_loop(scenario())


async def held_launch(app: FastAPI) -> asyncio.Task[None]:
    """The lifespan in a task of its own, returned once it has started and is held at its yield."""
    running = asyncio.Event()

    async def hold_the_launch() -> None:
        async with app.router.lifespan_context(app):
            running.set()
            await asyncio.Event().wait()  # held at its yield, as Starlette's lifespan task waits on uvicorn's next message

    launch = asyncio.create_task(hold_the_launch())
    await running.wait()
    return launch


def stop_by_force(app: FastAPI, slot: LaunchSlot, slow_cli: SlowCli) -> AtStop:
    async def scenario() -> AtStop:
        launch = await held_launch(app)
        await cancelled_write(slot, slow_cli)
        releasing = asyncio.create_task(release_once_stopping(slot, slow_cli))
        launch.cancel()  # what asyncio.run's teardown does to the lifespan task after a second Ctrl-C
        with pytest.raises(asyncio.CancelledError):
            await launch
        stopped = at_stop(slow_cli)  # no await between the lifespan task's end and this read
        await releasing
        return stopped

    return in_own_loop(scenario())


def release_if_the_loop_outlives_the_stop(slot: LaunchSlot, slow_cli: SlowCli) -> None:
    """Lets the stand-in end only if the loop still runs a margin after the stop began, as it does only while the stop waits for
    the child: a stop that did not wait has closed the loop by then, and the release never comes."""
    reload_task = slot.reload_task
    assert reload_task is not None
    reload_task.add_done_callback(lambda _: asyncio.get_running_loop().call_later(STOP_MARGIN_SECONDS, slow_cli.release))


def stop_by_teardown(app: FastAPI, slot: LaunchSlot, slow_cli: SlowCli) -> AtStop:
    """uvicorn's forced stop ends in asyncio.run's teardown, which cancels every task at once: the lifespan, the write and its drain."""
    async def scenario() -> list[asyncio.Task[Any]]:
        launch = await held_launch(app)
        writing = await running_write(slot, slow_cli)
        release_if_the_loop_outlives_the_stop(slot, slow_cli)
        return [launch, writing]  # held until asyncio.run has torn them down, so none is collected while it still runs

    in_own_loop(scenario())
    stopped = at_stop(slow_cli)  # the loop is closed: nothing has run since the teardown
    slow_cli.release()  # a stop that did not wait left its child waiting for this
    return stopped


@pytest.mark.parametrize("stop", [stop_gracefully, stop_by_force, stop_by_teardown],
                         ids=["a graceful stop", "a forced stop", "a forced stop's teardown, which cancels every task"])
def test_launch__when_it_stops_while_a_write_s_child_runs__then_the_stop_returns_only_after_the_child_ends(
    memory_project, owner_key_set, tmp_path, stop
):
    slow_cli, slot = SlowCli(tmp_path / "stand-in"), LaunchSlot()
    settings = WebSettings(project=memory_project, port=PUBLIC_PORT, refresh_seconds=NEVER_DUE_SECONDS)
    app = create_app(settings, layout=HarnessLayout(root=slow_cli.root), slot=slot)  # no runner: assemble_launch builds CliRunner as in production

    stopped = stop(app, slot, slow_cli)

    assert stopped == AtStop(child_done=True, child_running=False)


class UnansweredRunner:
    """A CLI call that never answers, so only a stop ends it; ScriptedRunner holds a write in a worker thread no stop can end."""

    def __init__(self) -> None:
        self.called = asyncio.Event()

    async def run(self, action: OwnerAction, dry_run: bool) -> CliResult:
        self.called.set()
        await asyncio.Event().wait()
        raise AssertionError("an unanswered call ended without a stop")

    async def finish_writes(self) -> None:
        """Its calls start no child."""


STAND_IN_LOGIN = OwnerSession(session_id="stand-in-login", created=0.0)


def preview_call(actions: OwnerActions) -> Coroutine[Any, Any, object]:
    return actions.preview(PREVIEWS, STAND_IN_LOGIN, OwnerForm(action=STAND_IN_WRITE))


def write_call(actions: OwnerActions) -> Coroutine[Any, Any, object]:
    confirm = issue_confirm(actions.confirm_key, STAND_IN_LOGIN.session_id, STAND_IN_WRITE, PREVIEWED.preview_digest(), time.time())
    return actions.write(WRITES, STAND_IN_LOGIN, OwnerForm(action=STAND_IN_WRITE, confirm=confirm))


@pytest.mark.parametrize(("call", "route"), [(preview_call, PREVIEWS), (write_call, WRITES)], ids=["a preview", "a write"])
def test_owner_call__when_a_forced_stop_s_teardown_cancels_it_while_the_cli_runs__then_one_stopped_line_names_its_action(
    memory_project, owner_key_set, call: Callable[[OwnerActions], Coroutine[Any, Any, object]], route
):
    runner, slot = UnansweredRunner(), LaunchSlot()
    settings = WebSettings(project=memory_project, port=PUBLIC_PORT, refresh_seconds=NEVER_DUE_SECONDS)
    app = create_app(settings, layout=HarnessLayout(root=REPOSITORY_ROOT), runner=runner, slot=slot)

    async def scenario() -> list[asyncio.Task[Any]]:
        launch = await held_launch(app)
        actions = slot.require().owner_actions
        assert actions is not None
        acting = asyncio.create_task(call(actions))
        await runner.called.wait()
        return [launch, acting]  # asyncio.run's teardown cancels each once, then runs it to its end

    acting = in_own_loop(scenario())[1]

    logged = [{name: line[name] for name in ("route", "result", "kind", "id", "rec_tag", "commits")} for line in attempt_lines(memory_project)]
    assert (acting.cancelled(), logged) == (True, [{"route": route, "result": "stopped", "kind": "verdict", "id": "D-T-9102",
                                                     "rec_tag": "rec:dd0a9124", "commits": []}])
