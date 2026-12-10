"""Each start of the app builds its launch's parts in its lifespan and drops them at its end: entered through the real uvicorn
command and through an opened and an unopened TestClient."""

from __future__ import annotations

import re
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from control_plane.tests.control_plane_runs import (CONTROL_PLANE_SOURCES, LOOPBACK, MAIN_APP, MEMORY_FOLDER, PUBLIC_PORT, START_SECONDS,
                                                   api_client, control_plane_app, free_ports, wait_until)
from control_plane.tests.record_memory import RECORD_MEMORY_FILES
from harness_control_plane.main import LAUNCH_RUNNING, LaunchSlot
from harness_control_plane.settings import SETTINGS_FILE_NAME
from kit.tests.helm_kit_runs import git_lines

STARTUP_FAILED = "Application startup failed"
STARTUP_FAILURE_EXIT = 3  # uvicorn's exit status when the lifespan refuses the start
FORBIDDEN_PROBLEM = {"type": "about:blank", "title": "Forbidden", "status": 403}
API_BASE = f"http://{LOOPBACK}:{PUBLIC_PORT}"
UNUSABLE_STARTS = [
    pytest.param({}, None, re.compile(r"^port$", re.MULTILINE), id="no port the browser opens"),
    pytest.param({"HARNESS_WEB_PORT": str(PUBLIC_PORT)}, "{not json", re.compile(re.escape(SETTINGS_FILE_NAME)),
                 id="a settings file that is not JSON"),
]
LIVE_REFRESH_SECONDS = 0.05
LIVE_SECONDS = 5
ROADMAP_FILE = "modules/billing/roadmap.json"
TASK_PATH = "/api/tasks/BIL-901"


@pytest.mark.parametrize(("chosen", "settings_text", "named"), UNUSABLE_STARTS)
def test_server__when_its_settings_cannot_be_used__then_it_refuses_to_start_naming_what_is_wrong(
    project, owner_environ, chosen, settings_text, named
):
    if settings_text is not None:
        settings_file = project / ".harness" / "state" / SETTINGS_FILE_NAME
        settings_file.parent.mkdir(parents=True, exist_ok=True)
        settings_file.write_text(settings_text)
    environ = {**owner_environ, "PYTHONPATH": str(project / CONTROL_PLANE_SOURCES), **chosen}

    started = subprocess.run([sys.executable, "-m", "uvicorn", MAIN_APP, "--host", LOOPBACK, "--port", str(free_ports(1)[0])],
                             cwd=project, env=environ, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=START_SECONDS)

    assert (started.returncode, STARTUP_FAILED in started.stderr) == (STARTUP_FAILURE_EXIT, True), started.stderr
    assert named.search(started.stderr), started.stderr


def test_app__when_a_request_reaches_it_while_no_launch_runs__then_it_is_refused_as_forbidden_with_the_one_problem_body(memory_project):
    unopened = TestClient(control_plane_app(memory_project), base_url=API_BASE)

    reply = unopened.get("/api/memory")

    assert (reply.status_code, reply.headers["content-type"], reply.json()) == (403, "application/problem+json", FORBIDDEN_PROBLEM)


def test_app__when_a_second_launch_starts_while_one_runs__then_it_is_refused_and_the_first_still_answers(memory_project):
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
