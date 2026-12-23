"""Helpers the Control Plane's tests share: the real app over a real memory, called in-process at a port nothing binds,
and the two servers the containers run, started directly on 127.0.0.1 in a project whose harness is a copy of this tree."""

from __future__ import annotations

import contextlib
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from http import HTTPStatus
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict

from harness_control_plane.layout import HarnessLayout, ProjectLocations
from harness_control_plane.main import LaunchSlot, create_app
from harness_control_plane.settings import WebSettings
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import FRONT_END_PACKAGES, make_repo, working_tree_copy

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PUBLIC_PORT = 18800  # nothing binds it: the app is called in-process
OTHER_PORT = 18801
TEST_OWNER_KEY = "test-owner-key-" + "k" * 32
# The label the CLI derives its proof key with (src/harness_core/harness.py), written out here so the server's copy
# is checked.
CLI_PROOF_CONTRACT_LABEL = b"helm-control-plane/cli-proof/v1"
MEMORY_FOLDER = "helm-memory"
MODULE = "billing"
ROADMAP = {"module": MODULE, "features": [{"id": "BIL-001", "title": "Send the invoice", "status": "pending"}]}
MEMORY_FILES = {"STANDARD.md": "# STANDARD\n", f"modules/{MODULE}/roadmap.json": json.dumps(ROADMAP) + "\n"}
NEVER_DUE_SECONDS = 3600.0  # longer than any test runs, so memory is read again only at the test's own check
MAIN_APP = "harness_control_plane.main:app"
OPEN_CLIENTS: ContextVar[contextlib.ExitStack] = ContextVar("open_clients")


def memory_locations(workspace: Path, memory: Path) -> ProjectLocations:
    """A project's folders with its memory at `memory` and its state folder where an install puts it."""
    return ProjectLocations(workspace_root=workspace, memory_dir=memory, state_dir=workspace / ".harness" / "state")


def control_plane_app(locations: ProjectLocations, port: int = PUBLIC_PORT, slot: LaunchSlot | None = None,
                      clock: Callable[[], float] = time.time, **chosen: object) -> FastAPI:
    """The real app over a real memory, reading it again on every request unless `chosen` says otherwise, at a public
    port nothing binds."""
    settings = WebSettings(project=locations, port=port, **{"refresh_seconds": 0, **chosen})
    return create_app(settings, layout=HarnessLayout(root=REPOSITORY_ROOT), slot=slot, clock=clock)


def opened(client: TestClient) -> TestClient:
    """The client entered, so its app's launch runs; the `open_clients` fixture ends it when the test ends."""
    return OPEN_CLIENTS.get().enter_context(client)


def api_client(locations: ProjectLocations, **chosen: object) -> TestClient:
    """The app entered over HTTP as Vite's proxy enters it: the Host names the public port."""
    return opened(TestClient(control_plane_app(locations, **chosen), base_url=f"http://{LOOPBACK}:{PUBLIC_PORT}",
                             raise_server_exceptions=False))


def checked_by_hand(locations: ProjectLocations, slot: LaunchSlot) -> FastAPI:
    """The real app with no check falling due: memory is read again only when the test runs the reload's check."""
    return control_plane_app(locations, slot=slot, refresh_seconds=NEVER_DUE_SECONDS)


def run_the_reload_check(client: TestClient, slot: LaunchSlot) -> None:
    """One change check and re-read, run on the app's own event loop."""
    assert client.portal is not None
    client.portal.call(slot.require().reader.refresh)


PROJECT_FOLDER = "my project"  # a space, so every path harness web passes on must be quoted
PROJECT_FILE = (
    '{"schema_version": 1, "owner": "human:mira", "memory_dir": "helm-memory", "profiles": ["~/.claude"], '
    '"wiring": "settings.local.json"}\n'
)
WEB_FOLDER = Path("harness") / "control_plane" / "web"
WEB_PACKAGES = WEB_FOLDER / "node_modules"
LOOPBACK = "127.0.0.1"
START_SECONDS, STOP_SECONDS, POLL_SECONDS = 30, 10, 0.05
PAGE_SECONDS = 30  # the first page load waits for Vite to pre-bundle Vue and its libraries
FETCH_SECONDS = 10  # a reply through Vite's proxy, the first one compiling nothing
CONNECT_SECONDS = 2  # a loopback connect answers at once or is refused
UNLOCK_URL = re.compile(r"Type it at http://helm-cp\.localhost:(\d+)/unlock")
UNLOCK_CODE = re.compile(r"^Unlock code: (\S+)$", re.MULTILINE)
CONTROL_PLANE_SOURCES = Path("harness") / "control_plane" / "src"
HARNESS_SOURCES = Path("harness") / "src"
VITE_ENTRY_IN_WEB = Path("node_modules") / "vite" / "bin" / "vite.js"
# Docker Desktop's CLI finds its socket and its compose plugin through its config folder, which a test's own HOME hides.
DOCKER_CLIENT_NAMES = ("DOCKER_HOST", "DOCKER_CONTEXT")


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


def accepts(host: str, port: int) -> bool:
    try:
        socket.create_connection((host, port), timeout=CONNECT_SECONDS).close()
    except OSError:
        return False
    return True


def wait_until(condition: Callable[[], bool], timeout: float, what: str) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"{what} did not happen within {timeout} s")
        time.sleep(POLL_SECONDS)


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


def free_ports(count: int) -> list[int]:
    """`count` different ports nothing listens on now; each stays bound until all are chosen, so none is picked twice."""
    with contextlib.ExitStack() as held:
        probes = [held.enter_context(socket.socket()) for _ in range(count)]
        for probe in probes:
            probe.bind((LOOPBACK, 0))
        return [probe.getsockname()[1] for probe in probes]


def docker_environ(environ: Mapping[str, str]) -> dict[str, str]:
    """`environ`, a test's own, with this machine's Docker client settings added and nothing else of the developer's shell."""
    return {**environ, "DOCKER_CONFIG": os.environ.get("DOCKER_CONFIG", str(Path.home() / ".docker")),
            **{name: os.environ[name] for name in DOCKER_CLIENT_NAMES if name in os.environ}}


def start_front_end(web_folder: Path, environ: Mapping[str, str], web_port: int, api_origin: str) -> subprocess.Popen[bytes]:
    """Vite as the web container runs it, with only the three settings the compose file gives it, but on 127.0.0.1."""
    settings = {"HELM_WEB_HOST": LOOPBACK, "HELM_WEB_PORT": str(web_port), "HELM_CP_API_ORIGIN": api_origin}
    return subprocess.Popen(["node", str(VITE_ENTRY_IN_WEB)], cwd=web_folder, env={"PATH": environ["PATH"], "HOME": environ["HOME"], **settings},
                            stdin=subprocess.DEVNULL, start_new_session=True)


def stop_in_session(process: subprocess.Popen[bytes]) -> None:
    """Teardown of a server started in a session of its own, which holds nothing else."""
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGKILL)
    process.wait(STOP_SECONDS)


def api_environ(project: Path, environ: Mapping[str, str], web_port: int) -> dict[str, str]:
    return {**environ, "PYTHONPATH": os.pathsep.join([str(project / CONTROL_PLANE_SOURCES), str(project / HARNESS_SOURCES)]),
            "HARNESS_WEB_PORT": str(web_port)}


def run_unlock(project: Path, environ: Mapping[str, str], web_port: int = PUBLIC_PORT) -> CommandResult:
    """`harness web unlock` as the api container runs it: the project copy's mint module, with the port the browser opens."""
    return ToolRunner(api_environ(project, environ, web_port)).run([sys.executable, "-m", "harness_control_plane.owner.mint"], cwd=project)


def serves(web_port: int) -> bool:
    try:
        return fetch(web_port, "/api/memory", f"{LOOPBACK}:{web_port}").status == HTTPStatus.OK
    except (OSError, http.client.HTTPException):
        return False


class ControlPlaneServers:
    """The two servers the containers run, started directly on 127.0.0.1 from the project's copy, each in a session of
    its own: uvicorn with the API's app, and Vite. CI runs the Vite guards and the screens through these."""

    def __init__(self, project: Path, environ: Mapping[str, str]) -> None:
        self.web_port, self.api_port = free_ports(2)
        # Vite first: node's start is the one that can fail, and a failed __init__ leaves no object to stop the other server.
        self.front_end = start_front_end(project / WEB_FOLDER, environ, self.web_port, f"http://{LOOPBACK}:{self.api_port}")
        self.api = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", MAIN_APP, "--host", LOOPBACK, "--port", str(self.api_port), "--no-proxy-headers",
             "--no-access-log", "--log-level", "warning"],
            cwd=project, env=api_environ(project, environ, self.web_port), stdin=subprocess.DEVNULL, start_new_session=True,
        )
        self.started_at = 0.0

    def wait_until_serving(self) -> None:
        """After this, a code minted now is later than the second the API started in."""
        wait_until(lambda: serves(self.web_port), START_SECONDS, "the Control Plane answering /api/memory through its front end")
        self.started_at = time.time()

    def stop(self) -> None:
        for process in (self.front_end, self.api):
            stop_in_session(process)
