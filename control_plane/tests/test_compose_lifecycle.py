"""Stacks that a test changes or ends, each its own: a commit to the host memory, an owner write through the API the page calls, the wrapper killed, a container stopped, and no stack at all."""

from __future__ import annotations

import json
import os
import signal
from pathlib import Path

import httpx2
import pytest

from control_plane.tests.control_plane_runs import (
    FETCH_SECONDS,
    LOOPBACK,
    MEMORY_FOLDER,
    STOP_SECONDS,
    TEST_OWNER_KEY,
    UNLOCK_CODE,
    control_plane_project,
    fetch,
    run_unlock,
    wait_until,
)
from control_plane.tests.door_runs import run_web
from control_plane.tests.host_runs import calls_folder
from control_plane.tests.owner_page import OwnerPage
from harness_control_plane.owner.keys import KEY_NAME
from helm_kit.commit_scan import SCAN_HOOK_NAME, SEED_CONFIG_FILE, CommitScan, is_kit_hook
from helm_kit.memory_seed import SEED_FOLDER
from helm_kit.runner import ToolRunner, git_output
from kit.tests.escalation_runs import EMPTY_ROADMAP, MODULE, run_project_script
from kit.tests.helm_kit_runs import REPOSITORY_ROOT, git_lines, write_files

pytestmark = pytest.mark.docker

HARNESS = "harness.py"
QUESTION_ID = f"Q-{MODULE}-0001"
ESCALATION_ID = "E-0001"
PARTIAL_WORDS = "Not yet: CSV first, ask again after the demo."
STOP_COMPOSE_SECONDS = 90  # compose stops the second container within its grace period
OWNER_UNLOCK, OWNER_PREVIEWS, OWNER_WRITES = "/api/owner/unlock", "/api/owner/previews", "/api/owner/writes"
COMMIT_SHOWS_SECONDS = 10  # the API reads the memory again every few seconds, never at a restart
NEW_MODULE = "shipping"
NEW_ROADMAP = {"module": NEW_MODULE, "features": [{"id": "SHP-001", "title": "Send the parcel", "status": "pending"}]}
# A question asked, claimed and escalated through the CLI as Helm does it, never a hand-written file.
ESCALATION_SETUP = [
    ["ask", MODULE, "--question", "Which export format ships first?", "--priority", "P1", "--category", "product", "--why", "the team cannot pick a format"],
    ["claim", QUESTION_ID, "--why", "Helm takes it to the owner"],
    ["escalate", MODULE, "--question", QUESTION_ID, "--reason", "adviser-conflict", "--title", "Export format order",
     "--recommendation", "Ship option A: it keeps both checks.", "--why", "the advisers disagree"],
]


def escalated_project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    """A project whose memory holds one escalated question and carries the kit's secret scan on every commit."""
    files = {f"modules/{MODULE}/dossier.md": f"# {MODULE}\n", f"modules/{MODULE}/roadmap.json": json.dumps(EMPTY_ROADMAP) + "\n",
             SEED_CONFIG_FILE: (REPOSITORY_ROOT / SEED_FOLDER / SEED_CONFIG_FILE).read_text()}
    project = control_plane_project(tmp_path, git_environ, files, link_packages=False)
    for arguments in ESCALATION_SETUP:
        ran = run_project_script(project, git_environ, HARNESS, arguments)
        assert ran.exit_code == 0, ran
    memory = project / MEMORY_FOLDER
    CommitScan(memory, REPOSITORY_ROOT / SEED_FOLDER, ToolRunner(git_environ)).add()
    assert is_kit_hook(memory / ".git" / "hooks" / SCAN_HOOK_NAME), "the kit's secret scan is not on the memory's commits"
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")
    return project


def test_page__when_a_record_is_committed_to_the_host_memory__then_it_shows_without_a_restart(
    tmp_path, git_environ, docker_pane_environ, start_docker_pane
):
    project = control_plane_project(tmp_path, git_environ, link_packages=False)
    pane = start_docker_pane(project, docker_pane_environ)
    host = f"{LOOPBACK}:{pane.web_port}"
    assert NEW_MODULE.encode() not in fetch(pane.web_port, "/api/memory", host).body
    runner = ToolRunner(git_environ)

    write_files(project / MEMORY_FOLDER, {f"modules/{NEW_MODULE}/roadmap.json": json.dumps(NEW_ROADMAP) + "\n"})
    git_output(runner, project / MEMORY_FOLDER, "add", "--all")
    git_output(runner, project / MEMORY_FOLDER, "commit", "--quiet", "-m", f"Add module {NEW_MODULE}")

    wait_until(lambda: NEW_MODULE.encode() in fetch(pane.web_port, "/api/memory", host).body, COMMIT_SHOWS_SECONDS,
               "the new module showing on the page")


def test_owner_write__when_the_owner_answers_through_the_page__then_exactly_one_record_is_committed_to_the_host_memory(
    tmp_path, git_environ, docker_pane_environ, start_docker_pane
):
    project = escalated_project(tmp_path, git_environ)
    memory = project / MEMORY_FOLDER
    tagged = run_project_script(project, git_environ, HARNESS, ["rectag", ESCALATION_ID])
    assert tagged.exit_code == 0, tagged
    pane = start_docker_pane(project, docker_pane_environ)
    commits_before = int(git_lines(memory, git_environ, "rev-list", "--count", "HEAD")[0])
    unlocked = run_unlock(project, pane.environ)
    code_match = UNLOCK_CODE.search(unlocked.stdout)
    assert code_match is not None, unlocked

    # The REST routes the Vue reply screen calls, through Vite's proxy, the API container and the relay to harness owner on the host.
    with httpx2.Client(base_url=f"http://{LOOPBACK}:{pane.web_port}", timeout=FETCH_SECONDS) as browser:
        page = OwnerPage(browser, pane.web_port)
        unlocked_reply = page.post(OWNER_UNLOCK, {"code": code_match.group(1)})
        assert unlocked_reply.status_code == 200, unlocked_reply.text
        asked = {"kind": "answer", "question_id": QUESTION_ID, "mode": "partial", "rec_tag": tagged.stdout.strip(),
                 "words": PARTIAL_WORDS, "csrf": unlocked_reply.json()["csrf"]}
        preview = page.post(OWNER_PREVIEWS, asked)
        assert preview.status_code == 200, preview.text
        written = page.post(OWNER_WRITES, {**asked, "confirm": preview.json()["confirm"]})  # what Write it posts

    assert (written.status_code, written.json()["status"]) == (200, "written"), written.text
    commits_after = int(git_lines(memory, git_environ, "rev-list", "--count", "HEAD")[0])
    assert commits_after == commits_before + 1
    assert QUESTION_ID in "\n".join(git_lines(memory, git_environ, "log", "-1", "--format=%B"))
    assert git_lines(memory, git_environ, "log", "-1", "--format=%cn") == git_lines(memory, git_environ, "config", "user.name")


def test_harness_web__when_this_projects_stack_is_running_and_its_wrapper_is_gone__then_a_second_start_is_refused(
    tmp_path, git_environ, docker_pane_environ, start_docker_pane
):
    project = control_plane_project(tmp_path, git_environ, link_packages=False)
    pane = start_docker_pane(project, docker_pane_environ)
    os.kill(pane.door.process.pid, signal.SIGKILL)  # the wrapper alone: compose and the containers keep running
    pane.door.process.wait(STOP_SECONDS)

    second = run_web(project, pane.environ)

    stop_command = f"docker compose -p {pane.name} down"
    assert second.exit_code == 2, second
    assert f"already running at http://{LOOPBACK}:{pane.web_port}/" in second.stderr
    assert stop_command in second.stderr
    stopped = pane.docker("compose", "-p", pane.name, "down")
    assert stopped.exit_code == 0, stopped
    assert pane.container_ids() == []


def test_stack__when_one_container_stops__then_the_other_stops(
    tmp_path, git_environ, docker_pane_environ, start_docker_pane
):
    project = control_plane_project(tmp_path, git_environ, link_packages=False)
    pane = start_docker_pane(project, docker_pane_environ)
    (web,) = pane.container_ids("web")

    stopped = pane.docker("stop", web)

    assert stopped.exit_code == 0, stopped
    pane.door.wait_until_ended(STOP_COMPOSE_SECONDS)  # the wrapper ends; compose's own exit code is compose's
    assert pane.container_ids() == []
    assert list(calls_folder(project).iterdir()) == []


def test_unlock__when_no_stack_runs_for_the_project__then_it_refuses_saying_how_to_start_it(
    tmp_path, git_environ, docker_pane_environ, docker_daemon
):
    project = control_plane_project(tmp_path, git_environ, link_packages=False)
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")

    unlocked = run_unlock(project, docker_pane_environ)

    assert unlocked.exit_code == 2, unlocked
    assert "start it with: harness web" in unlocked.stderr
    assert "Unlock code" not in unlocked.stdout
