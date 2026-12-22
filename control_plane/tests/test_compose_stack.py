"""One real stack, started by `harness web` in a project whose harness is a copy of this tree, looked at from the host:
the memory it serves on the given ports, published on loopback only, the app's sources compiled by an image with runtime
packages only, a host commit it shows without a restart, and one owner write that lands in the host memory as the owner.
They all share the stack, whose first start builds both images."""

from __future__ import annotations

import json
import math
import os
import shutil
import signal
import subprocess
import time
from collections.abc import Iterator
from http import HTTPStatus
from pathlib import Path
from urllib.parse import urlencode

import pytest

from control_plane.tests.control_plane_runs import (LOOPBACK, MEMORY_FILES, MEMORY_FOLDER, MODULE, REPOSITORY_ROOT, STOP_SECONDS,
                                                   TEST_OWNER_KEY, UNLOCK_CODE, UNLOCK_URL, Reply, control_plane_project,
                                                   docker_environ, fetch, free_ports, serves, wait_until)
from control_plane.tests.loop_runs import is_running
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES, SHOWN_TAG, VERDICT_ON, record_text
from harness_control_plane.owner.keys import KEY_NAME
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import EXECUTABLE_MODE, git_lines, isolated_git_environ
from kit.tests.hook_runs import give_environment

pytestmark = pytest.mark.docker

STACK_START_SECONDS = 600  # a first start builds both images, five minutes by the budget on a 50 Mbit/s link
SHUTDOWN_SECONDS = 60  # compose gives each container 10 s to stop
LIVE_SECONDS = 5  # the reload's 2 s and one request
NEXT_SECOND_SECONDS = 2
OWNER_HOST_NAME = "helm-cp.localhost"
FORM_TYPE = "application/x-www-form-urlencoded"
OWNER_API = "/api/owner"
APP_PAGE = b'<div id="app"></div>'
COMPOSE_FOLDER = Path("harness") / "control_plane"
PRE_COMMIT_HOOK = REPOSITORY_ROOT / "kit" / "memory-seed" / "git-hooks" / "pre-commit"
HOST_RECORD_ID = "D-T-9201"  # in the range the CLI keeps for fixtures and never assigns
PROJECT_LABEL = "com.docker.compose.project"


class RunningStack:
    """`harness web` run by the owner in the foreground, in a session of its own, its output in a file."""

    def __init__(self, folder: Path, *, chat_on: bool = False, added: dict[str, str] | None = None) -> None:
        """`added` goes into the environment harness web is started with, as the owner's shell might hold it."""
        home = folder / "home"
        home.mkdir()
        self.project = control_plane_project(folder, isolated_git_environ(home), {**MEMORY_FILES, **OWNER_MEMORY_FILES})
        give_environment(self.project)  # harness web reads the project file on harness/.venv's python
        if chat_on:  # the settings file harness web reads, holding the line that turns the chat on
            settings_file = self.project / ".harness" / "state" / "harness-web.json"
            settings_file.parent.mkdir(parents=True)
            settings_file.write_text('{"chat": "on"}\n')
        hook = self.project / MEMORY_FOLDER / ".git" / "hooks" / "pre-commit"
        shutil.copy2(PRE_COMMIT_HOOK, hook)  # so gitleaks really runs on the owner's commit
        hook.chmod(EXECUTABLE_MODE)
        (self.project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")  # read by compose's env_file, never exported
        self.web_port, self.api_port = free_ports(2)
        self.environ = {**docker_environ(isolated_git_environ(home)), "HELM_WEB_PORT": str(self.web_port), "HELM_API_PORT": str(self.api_port),
                        **(added or {})}
        self.log = folder / "harness-web.log"
        with self.log.open("w") as output:
            self.process = subprocess.Popen([str(self.project / "harness" / "bin" / "harness"), "web"], cwd=self.project, env=self.environ,
                                            stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
        self.ready_at = 0.0
        self.name = ""

    def docker(self, *arguments: str) -> CommandResult:
        return ToolRunner(self.environ).run(["docker", *arguments], cwd=self.project)

    def compose_names(self) -> set[str]:
        label = f"label=com.docker.compose.project.working_dir={self.project / COMPOSE_FOLDER}"
        return set(self.docker("ps", "--all", "--filter", label, "--format", f'{{{{.Label "{PROJECT_LABEL}"}}}}').stdout.split())

    def start(self) -> None:
        wait_until(lambda: serves(self.web_port) or self.process.poll() is not None, STACK_START_SECONDS, "the stack answering /api/memory")
        assert serves(self.web_port), self.log.read_text()
        self.ready_at = time.time()
        (self.name,) = self.compose_names()

    def host_bindings(self, service: str) -> list[str]:
        """Every host address Docker publishes the service's container on, as `ip:port`."""
        container = self.docker("ps", "--quiet", "--filter", f"label={PROJECT_LABEL}={self.name}",
                                "--filter", f"label=com.docker.compose.service={service}").stdout.strip()
        ports = json.loads(self.docker("inspect", "--format", "{{json .NetworkSettings.Ports}}", container).stdout)
        return [f"{binding['HostIp']}:{binding['HostPort']}" for bindings in ports.values() for binding in bindings or []]

    def stop(self) -> None:
        """Ctrl-C, as the owner stops it; then the stack and its images go, while Docker's build cache stays."""
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGINT)
            try:
                self.process.wait(SHUTDOWN_SECONDS)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)
                self.process.wait(STOP_SECONDS)
        for name in self.compose_names():
            self.docker("compose", "--project-name", name, "down", "--rmi", "local")


@pytest.fixture(scope="module")
def stack(tmp_path_factory: pytest.TempPathFactory) -> Iterator[RunningStack]:
    running = RunningStack(tmp_path_factory.mktemp("compose-stack"))
    try:
        running.start()
        yield running
    finally:
        running.stop()


def test_harness_web__when_started_with_two_ports__then_it_serves_this_project_s_memory_on_them(stack):
    host = f"{LOOPBACK}:{stack.web_port}"

    page, memory = fetch(stack.web_port, "/", host), fetch(stack.web_port, "/api/memory", host)

    assert (page.status, APP_PAGE in page.body) == (HTTPStatus.OK, True)
    assert {key: json.loads(memory.body)[key] for key in ("name", "modules")} == {"name": MEMORY_FOLDER, "modules": [MODULE]}


def test_harness_web__when_started_with_two_ports__then_docker_publishes_each_container_on_loopback_only(stack):
    bindings = {service: stack.host_bindings(service) for service in ("api", "web")}

    assert bindings == {"api": [f"{LOOPBACK}:{stack.api_port}"], "web": [f"{LOOPBACK}:{stack.web_port}"]}


def test_front_end__when_its_image_holds_only_runtime_packages__then_vite_compiles_the_app_s_component_and_stylesheet(stack):
    host = f"{LOOPBACK}:{stack.web_port}"

    component, styles = fetch(stack.web_port, "/src/App.vue", host), fetch(stack.web_port, "/src/styles/theme.css", host)

    assert (component.status, component.headers.get("content-type", "").startswith("text/javascript"),
            b"<template>" in component.body) == (HTTPStatus.OK, True, False), component.body
    assert (styles.status, b"--color-bg" in styles.body, b"@theme" in styles.body) == (HTTPStatus.OK, True, False), styles.body


def test_memory__when_a_record_is_committed_on_the_host__then_the_page_answers_it_without_a_restart(stack):
    memory = stack.project / MEMORY_FOLDER
    path, host = f"/api/decisions/{HOST_RECORD_ID}", f"{LOOPBACK}:{stack.web_port}"
    assert fetch(stack.web_port, path, host).status == HTTPStatus.NOT_FOUND
    (memory / "decisions" / f"{HOST_RECORD_ID}.md").write_text(record_text(
        {"id": HOST_RECORD_ID, "status": "pending-review", "decided_by": "lead", "recorded_at": "2026-11-07T12:00:00Z"},
        f"{HOST_RECORD_ID} · Send reminders by post", {"Decision": "Send reminders by post."}))

    git_lines(memory, stack.environ, "add", "--all")
    git_lines(memory, stack.environ, "commit", "--quiet", "--no-verify", "-m", f"{HOST_RECORD_ID} decision")

    wait_until(lambda: fetch(stack.web_port, path, host).status == HTTPStatus.OK, LIVE_SECONDS, "the host's record answered through the page")
    assert HOST_RECORD_ID.encode() in fetch(stack.web_port, path, host).body


def owner_post(stack: RunningStack, path: str, fields: dict[str, str], cookie: str = "") -> Reply:
    """A form POST as the owner's page sends it: on the owner host, through the web port."""
    owner_host = f"{OWNER_HOST_NAME}:{stack.web_port}"
    headers = {"Origin": f"http://{owner_host}", "Sec-Fetch-Site": "same-origin", "Content-Type": FORM_TYPE, **({"Cookie": cookie} if cookie else {})}
    return fetch(stack.web_port, path, owner_host, "POST", headers, urlencode(fields).encode())


def test_owner_write__when_confirmed_through_the_page__then_one_commit_lands_in_the_host_memory_made_as_the_owner(stack):
    assert KEY_NAME not in stack.environ  # the key reaches the container from <project>/.env alone
    memory = stack.project / MEMORY_FOLDER
    head_before = git_lines(memory, stack.environ, "rev-parse", "HEAD")[0]
    wait_until(lambda: time.time() >= math.ceil(stack.ready_at), NEXT_SECOND_SECONDS, "the second after the start")
    unlocked = ToolRunner(stack.environ).run([str(stack.project / "harness" / "bin" / "harness"), "web", "unlock"], cwd=stack.project)
    code = UNLOCK_CODE.search(unlocked.stdout)
    assert code is not None and UNLOCK_URL.findall(unlocked.stdout) == [str(stack.web_port)], unlocked

    granted = owner_post(stack, f"{OWNER_API}/unlock", {"code": code.group(1)})
    assert granted.status == HTTPStatus.OK, granted
    cookie = granted.headers["set-cookie"].split(";")[0]
    verdict = {"kind": "verdict", "decision_id": VERDICT_ON, "verdict": "ok", "rec_tag": SHOWN_TAG, "csrf": json.loads(granted.body)["csrf"]}
    previewed = owner_post(stack, f"{OWNER_API}/previews", verdict, cookie)
    written = owner_post(stack, f"{OWNER_API}/writes", {**verdict, "confirm": json.loads(previewed.body)["confirm"]}, cookie)

    assert written.status == HTTPStatus.OK, written
    new_commits = git_lines(memory, stack.environ, "rev-list", f"{head_before}..HEAD")
    assert len(new_commits) == 1, new_commits
    trailers = git_lines(memory, stack.environ, "log", "-1", "--format=%(trailers:key=Channel,valueonly)", new_commits[0])
    assert [line for line in trailers if line] == ["control-pane"]
    assert stack.docker("compose", "--project-name", stack.name, "exec", "-T", "api", "id", "-u").stdout.strip() == str(os.getuid())


CHAT_HEARTBEAT = Path(".harness") / "state" / "control-pane" / "chat" / "worker.alive"
WORKER_START_SECONDS = 30  # the worker starts before compose, so it beats long before the stack serves
AN_API_KEY = {"ANTHROPIC_API_KEY": "sk-ant-invented-for-the-test"}  # the worker refuses to start, and never beats, if it sees one


def test_harness_web__when_the_chat_is_on_with_an_api_key_in_its_environment__then_its_worker_runs_without_the_key_and_stops_with_the_stack(
    tmp_path
):
    stack = RunningStack(tmp_path, chat_on=True, added=AN_API_KEY)
    heartbeat = stack.project / CHAT_HEARTBEAT
    try:
        stack.start()
        wait_until(heartbeat.exists, WORKER_START_SECONDS, "the chat worker's first heartbeat")
        worker = int(heartbeat.read_text())
        running_with_the_stack = is_running(worker)
    finally:
        stack.stop()

    wait_until(lambda: not is_running(worker), STOP_SECONDS, "the chat worker gone with the stack")
    assert running_with_the_stack
