"""Helpers the Control Plane's tests share: the real app over a real memory, called in-process at a port nothing binds,
HTTP calls to a running pane, and a project whose harness is a copy of this tree."""

from __future__ import annotations

import http.client
import json
import os
import re
import socket
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict

from harness_control_plane.app import create_app
from harness_control_plane.layout import ProjectLocations
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.owner.runner import OwnerRunner
from harness_control_plane.settings import WebSettings
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import FRONT_END_PACKAGES, make_repo, working_tree_copy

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
    return create_app(settings, PublicOrigin(port=port), runner=runner, clock=clock)


def api_client(locations: ProjectLocations, **chosen: object) -> TestClient:
    """The app entered over HTTP as Vite's proxy enters it: the Host names the public port."""
    return TestClient(control_plane_app(locations, **chosen), base_url=f"http://{LOOPBACK}:{PUBLIC_PORT}",
                      raise_server_exceptions=False)


def checked_by_hand(locations: ProjectLocations) -> FastAPI:
    """The real app with no refresher running and no check falling due: memory is read again only when the test runs the refresher's check."""
    return control_plane_app(locations, refresh_seconds=NEVER_DUE_SECONDS)


def run_the_refreshers_check(app: FastAPI) -> None:
    app.state.cache.refresh_now()


PROJECT_FOLDER = "my project"  # a space, so every path `harness web` passes to compose must stay one word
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
URL_LINE = re.compile(r"^Control Plane: http://127\.0\.0\.1:(\d+)/$", re.MULTILINE)
UNLOCK_URL = re.compile(r"Type it at http://helm-cp\.localhost:(\d+)/owner/unlock")
UNLOCK_CODE = re.compile(r"^Unlock code: (\S+)$", re.MULTILINE)


class Reply(BaseModel):
    """One HTTP reply; header names lower-cased, because uvicorn sends them so and Vite as written."""

    model_config = ConfigDict(frozen=True)

    status: int
    headers: dict[str, str]
    body: bytes


def control_plane_project(tmp_path: Path, git_environ: dict[str, str], memory_files: Mapping[str, str] = MEMORY_FILES,
                          link_packages: bool = True) -> Path:
    """A project whose harness is a copy of this tree; with `link_packages`, this checkout's front-end packages are linked in for a host Vite."""
    project = tmp_path.resolve() / PROJECT_FOLDER
    working_tree_copy(project / "harness", git_environ)
    if link_packages and FRONT_END_PACKAGES.is_dir():
        (project / WEB_PACKAGES).symlink_to(FRONT_END_PACKAGES, target_is_directory=True)
    (project / ".harness").mkdir()
    (project / ".harness" / "project.json").write_text(PROJECT_FILE)
    make_repo(project / MEMORY_FOLDER, git_environ, memory_files)
    return project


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


def run_unlock(project: Path, environ: Mapping[str, str], *arguments: str) -> CommandResult:
    return ToolRunner(dict(environ)).run([str(project / "harness/bin/harness"), "web", "unlock", *arguments], cwd=project)
