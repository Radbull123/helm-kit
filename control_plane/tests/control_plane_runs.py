"""Helpers the Control Plane's tests share: the real app over a real memory, called in-process at a port nothing binds,
and `harness web` as the owner starts it, in a project whose harness is a copy of this tree."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict

from harness_control_plane.app import create_app
from harness_control_plane.layout import HarnessLayout, ProjectLocations
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.owner.runner import OwnerRunner
from harness_control_plane.settings import WebSettings
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import EXECUTABLE_MODE, FRONT_END_PACKAGES, make_repo, working_tree_copy

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PUBLIC_PORT = 18800  # nothing binds it: the app is called in-process
OTHER_PORT = 18801
TEST_OWNER_KEY = "test-owner-key-" + "k" * 32
# The label the CLI derives its proof key with (bin/harness.py), written out here so the server's copy is checked.
CLI_PROOF_CONTRACT_LABEL = b"helm-control-plane/cli-proof/v1"
MEMORY_FOLDER = "helm-memory"
MODULE = "billing"
ROADMAP = {"module": MODULE, "features": [{"id": "BIL-001", "title": "Send the invoice", "status": "pending"}]}
MEMORY_FILES = {"STANDARD.md": "# STANDARD\n", f"modules/{MODULE}/roadmap.json": json.dumps(ROADMAP) + "\n"}
NEVER_DUE_SECONDS = 3600.0  # longer than any test runs, so memory is read again only at the test's own check


def memory_locations(workspace: Path, memory: Path) -> ProjectLocations:
    """A project's folders with its memory at `memory` and its state folder where an install puts it."""
    return ProjectLocations(workspace_root=workspace, memory_dir=memory, state_dir=workspace / ".harness" / "state")


def control_plane_app(locations: ProjectLocations, port: int = PUBLIC_PORT, *, runner: OwnerRunner | None = None,
                      clock: Callable[[], float] = time.time, **chosen: object) -> FastAPI:
    """The real app over a real memory, reading it again on every request unless `chosen` says otherwise, at a public
    port nothing binds; a test that drives owner writes gives its own runner and clock."""
    settings = WebSettings(project=locations, **{"refresh_seconds": 0, **chosen})
    return create_app(settings, PublicOrigin(port=port), layout=HarnessLayout(root=REPOSITORY_ROOT), runner=runner, clock=clock)


def api_client(locations: ProjectLocations, **chosen: object) -> TestClient:
    """The app entered over HTTP as Vite's proxy enters it: the Host names the public port."""
    return TestClient(control_plane_app(locations, **chosen), base_url=f"http://{LOOPBACK}:{PUBLIC_PORT}",
                      raise_server_exceptions=False)


def checked_by_hand(locations: ProjectLocations) -> FastAPI:
    """The real app with no refresher running and no check falling due: memory is read again only when the test runs the refresher's check."""
    return control_plane_app(locations, refresh_seconds=NEVER_DUE_SECONDS)


def run_the_refreshers_check(app: FastAPI) -> None:
    app.state.cache.refresh_now()


PROJECT_FOLDER = "my project"  # a space, so every path the launcher passes on must be quoted
PROJECT_FILE = (
    '{"schema_version": 1, "owner": "human:mira", "memory_dir": "helm-memory", "profiles": ["~/.claude"], '
    '"wiring": "settings.local.json"}\n'
)
WEB_FOLDER = Path("harness") / "control_plane" / "web"
WEB_PACKAGES = WEB_FOLDER / "node_modules"
RUN_FOLDER = Path(".harness") / "state" / "control-plane"
LOOPBACK = "127.0.0.1"
PREFERRED_PORT_FIRST, PREFERRED_PORT_COUNT, RUN_KEY_DIGITS = 18766, 100, 12  # the spec's rules, §7.1
START_SECONDS, STOP_SECONDS, POLL_SECONDS = 30, 10, 0.05
PAGE_SECONDS = 30  # the first page load waits for Vite to pre-bundle Vue and its libraries
FETCH_SECONDS = 10  # a reply through Vite's proxy, the first one compiling nothing
CONNECT_SECONDS = 2  # a loopback connect answers at once or is refused
URL_LINE = re.compile(r"^Control Plane: http://127\.0\.0\.1:(\d+)/$", re.MULTILINE)
UNLOCK_URL = re.compile(r"Type it at http://helm-cp\.localhost:(\d+)/owner/unlock")
UNLOCK_CODE = re.compile(r"^Unlock code: (\S+)$", re.MULTILINE)
REPORT_FD_NAME = "HELM_CP_REPORT_FD"
CHOSEN_NAMES = {"HELM_CP_API_ORIGIN", "HELM_CP_PREFERRED_PORT", "HELM_CP_STRICT_PORT", "HELM_CP_LAUNCHER_PID", REPORT_FD_NAME}
RECORDING_NODE = '#!/bin/sh\nenv >> {record}\necho -- >> {record}\nexec {node} "$@"\n'
# A version manager's shim: node runs as the shim's child, so the front end's parent is the shim, not the launcher.
WRAPPER_NODE = '#!/bin/sh\n{node} "$@"\n'
# Answers every call with a version and records what it was asked, so a start that went past the version shows up.
VERSION_NODE = '#!/bin/sh\necho "$@" >> {record}\necho v{version}\n'
# Answers the version and the configuration load and asks for nothing, so `harness web` gets past its checks; what
# follows is the stand-in front end.
STAND_IN_FRONT_END_PRELUDE = """#!{python}
import os, signal, sys, time
if sys.argv[1:] == ["--version"]:
    print("v22.12.0")
    sys.exit(0)
if "--input-type=module" in sys.argv:
    sys.exit(0)
"""
# Notes its pid before it reports, so a test can tell whether the launcher stopped it.
FALSE_REPORT_NODE = STAND_IN_FRONT_END_PRELUDE + """with open({started!r}, "w") as started:
    started.write(str(os.getpid()))
os.write(int(os.environ["HELM_CP_REPORT_FD"]), b'{{"address": "0.0.0.0", "port": {port}}}\\n')
time.sleep(60)
"""
# Says it has started and never reports a port, so a signal it outlives found the launcher waiting.
SILENT_FRONT_END = """with open({started!r} + ".part", "w") as started:
    started.write(str(os.getpid()))
os.replace({started!r} + ".part", {started!r})
time.sleep(60)
"""
SILENT_NODE = STAND_IN_FRONT_END_PRELUDE + SILENT_FRONT_END
# Silent too, and outlives SIGTERM, marking that it was asked: the launcher's stop then waits out its grace.
DEAF_NODE = STAND_IN_FRONT_END_PRELUDE + """signal.signal(signal.SIGTERM, lambda *_: open({stop_asked!r}, "w").close())
""" + SILENT_FRONT_END
# Records that it was asked its version, then takes its time answering.
SLOW_VERSION_NODE = '#!/bin/sh\necho "$@" >> {record}\nsleep 60\n'
LEFTOVER_RECORD = {"ui_address": LOOPBACK, "ui_port": 1, "api_address": LOOPBACK, "api_port": 2,
                   "started_at": "2026-11-17T00:00:00Z"}


class Reply(BaseModel):
    """One HTTP reply; header names lower-cased, because uvicorn sends them so and Vite as written."""

    model_config = ConfigDict(frozen=True)

    status: int
    headers: dict[str, str]
    body: bytes


def control_plane_project(tmp_path: Path, git_environ: dict[str, str], memory_files: Mapping[str, str] = MEMORY_FILES) -> Path:
    """A project whose harness is a copy of this tree, with this checkout's front-end packages linked in."""
    project = tmp_path.resolve() / PROJECT_FOLDER
    working_tree_copy(project / "harness", git_environ)
    if FRONT_END_PACKAGES.is_dir():
        (project / WEB_PACKAGES).symlink_to(FRONT_END_PACKAGES, target_is_directory=True)
    (project / ".harness").mkdir()
    (project / ".harness" / "project.json").write_text(PROJECT_FILE)
    make_repo(project / MEMORY_FOLDER, git_environ, memory_files)
    return project


def run_key(memory: Path) -> str:
    return hashlib.sha256(str(memory.resolve()).encode()).hexdigest()[:RUN_KEY_DIGITS]


def preferred_port(project: Path, memory: Path) -> int:
    digest = hashlib.sha256(f"{project.resolve()}\0{memory.resolve()}".encode()).hexdigest()
    return PREFERRED_PORT_FIRST + int(digest, 16) % PREFERRED_PORT_COUNT


def record_file(project: Path, memory: Path) -> Path:
    return project / RUN_FOLDER / f"{run_key(memory)}.json"


def lock_file(project: Path, memory: Path) -> Path:
    return project / RUN_FOLDER / f"{run_key(memory)}.lock"


def leftover_record(project: Path, memory: Path, text: str) -> None:
    """A record left by a run that ended, beside a lock file nobody holds."""
    record_file(project, memory).parent.mkdir(parents=True, exist_ok=True)
    record_file(project, memory).write_text(text)
    lock_file(project, memory).touch()


def port_is_free(port: int) -> bool:
    with socket.socket() as probe:
        try:
            probe.bind((LOOPBACK, port))
        except OSError:
            return False
    return True


def accepts(host: str, port: int) -> bool:
    try:
        socket.create_connection((host, port), timeout=CONNECT_SECONDS).close()
    except OSError:
        return False
    return True


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def wait_until(condition: Callable[[], bool], timeout: float, what: str) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"{what} did not happen within {timeout} s")
        time.sleep(POLL_SECONDS)


def holds_for(condition: Callable[[], bool], span: float) -> bool:
    """Whether `condition` stays true for the whole span; only a span can show that something does not happen."""
    deadline = time.monotonic() + span
    while time.monotonic() < deadline:
        if not condition():
            return False
        time.sleep(POLL_SECONDS)
    return True


def fetch(port: int, path: str, host: str, method: str = "GET", headers: Mapping[str, str] | None = None,
          body: bytes | None = None, connect_to: str = LOOPBACK) -> Reply:
    connection = http.client.HTTPConnection(connect_to, port, timeout=FETCH_SECONDS)
    try:
        connection.request(method, path, body=body, headers={"Host": host, **(headers or {})})
        answer = connection.getresponse()
        received = {name.lower(): value for name, value in answer.getheaders()}
        return Reply(status=answer.status, headers=received, body=answer.read())
    finally:
        connection.close()


def stand_in_node(folder: Path, script: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "node").write_text(script)
    (folder / "node").chmod(EXECUTABLE_MODE)
    return folder


def path_without(environ: Mapping[str, str], tools: frozenset[str], folder: Path) -> dict[str, str]:
    """`environ` with a PATH of one folder linking every program its PATH finds but `tools`, the first found of each name."""
    folder.mkdir(parents=True)
    for path_folder in map(Path, environ["PATH"].split(os.pathsep)):
        programs = sorted(path_folder.iterdir()) if path_folder.is_dir() else []
        for program in programs:
            link = folder / program.name
            if program.name not in tools and not link.is_symlink() and is_program(program):
                link.symlink_to(program)
    return {**environ, "PATH": str(folder)}


def is_program(path: Path) -> bool:
    """An executable file; one this user may not even look at (some of /usr/sbin) is none."""
    try:
        return path.is_file() and os.access(path, os.X_OK)
    except PermissionError:
        return False


def node_first(environ: Mapping[str, str], node_folder: Path) -> dict[str, str]:
    """`environ` with `node_folder` first on PATH, so its node is the one found."""
    return {**environ, "PATH": f"{node_folder}{os.pathsep}{environ['PATH']}"}


def run_unlock(project: Path, environ: Mapping[str, str], *arguments: str) -> CommandResult:
    return ToolRunner(dict(environ)).run([str(project / "harness/bin/harness"), "web", "unlock", *arguments], cwd=project)


class HarnessWeb:
    """`harness web` as the owner starts it, in a session of its own so a test signals it alone; output read as it comes."""

    def __init__(self, project: Path, environ: Mapping[str, str], *arguments: str) -> None:
        self.project = project
        self.front_end_pid: int | None = None
        self.lines: list[str] = []
        self.lines_guard = threading.Lock()
        self.process = subprocess.Popen(
            [str(project / "harness/bin/harness"), "web", *arguments], cwd=project, env=dict(environ),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True,
        )
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.process.stdout:
            with self.lines_guard:
                self.lines.append(line.rstrip("\n"))

    def output(self) -> str:
        with self.lines_guard:
            return "\n".join(self.lines)

    def has_url(self) -> bool:
        return URL_LINE.search(self.output()) is not None

    def port(self, timeout: float = START_SECONDS, memory: Path | None = None) -> int:
        wait_until(lambda: self.has_url() or self.process.poll() is not None, timeout, "the URL line")
        found = URL_LINE.search(self.output())
        assert found is not None, self.output()
        self.front_end_pid = self.record(memory)["front_end_pid"]
        return int(found.group(1))

    def record(self, memory: Path | None = None) -> dict[str, object]:
        return json.loads(record_file(self.project, memory or self.project / MEMORY_FOLDER).read_text())

    def adopt_front_end(self, pid: int) -> None:
        """A front end the test saw start before the launcher recorded it, so teardown stops it when the launcher did not."""
        self.front_end_pid = pid

    def signal(self, number: int) -> None:
        os.killpg(self.process.pid, number)

    def ended(self, timeout: float = STOP_SECONDS) -> int:
        return self.process.wait(timeout)

    def stop(self) -> None:
        """Teardown: the launcher's group, then the front end it was seen to start; nothing else is ever signalled."""
        if self.process.poll() is None:
            self.signal(signal.SIGKILL)
        self.process.wait(STOP_SECONDS)
        if self.front_end_pid is not None and pid_alive(self.front_end_pid):
            os.killpg(self.front_end_pid, signal.SIGKILL)
