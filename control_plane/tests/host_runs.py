"""The processes a test starts on the host in place of the containers: the API as `uvicorn --factory` runs it in `api`, and, from the front-end tasks on, Vite as it runs in `web`.

Test infrastructure only: nothing in `bin/` or the package starts either this way."""

from __future__ import annotations

import hashlib
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path

from control_plane.tests.control_plane_runs import (
    LOOPBACK,
    MEMORY_FOLDER,
    PAGE_SECONDS,
    STOP_SECONDS,
    WEB_FOLDER,
    fetch,
    wait_until,
)
from harness_control_plane.launch.ports import API_PORT_VARIABLE, WEB_PORT_VARIABLE
from harness_control_plane.owner.relay import RELAY_POLL_SECONDS, OwnerRelay
from kit.tests.helm_kit_runs import stand_in_uv

STACK_PREFIX = "helm-cp-"
STACK_DIGITS = 12
STATE_FOLDER = Path(".harness") / "state"


def free_ports(count: int) -> list[int]:
    """`count` distinct free ports on 127.0.0.1, found by binding them all at once and releasing them."""
    sockets = [socket.socket() for _ in range(count)]
    try:
        for held in sockets:
            held.bind((LOOPBACK, 0))
        return [held.getsockname()[1] for held in sockets]
    finally:
        for held in sockets:
            held.close()


def launch_environ(folder: Path, home: str, *tool_folders: Path) -> dict[str, str]:
    """What the owner's terminal holds when it runs `harness web`: `tool_folders` first on PATH, then the stand-in uv (the
    project's real environment takes a network to build), a home of its own, and two free ports given at launch."""
    uv_folder = stand_in_uv(folder / "uv-bin", shutil.which("uv"))
    web_port, api_port = free_ports(2)
    path = os.pathsep.join([*map(str, tool_folders), str(uv_folder), os.environ["PATH"]])
    return {"PATH": path, "HOME": home, WEB_PORT_VARIABLE: str(web_port), API_PORT_VARIABLE: str(api_port)}


def stack_name(project: Path, memory: Path) -> str:
    """The spec's compose project name: helm-cp- and the first 12 hex digits of sha256(project NUL memory), both resolved."""
    digest = hashlib.sha256(f"{project.resolve()}\0{memory.resolve()}".encode()).hexdigest()
    return STACK_PREFIX + digest[:STACK_DIGITS]


def calls_folder(project: Path, memory: Path | None = None) -> Path:
    """Where this stack's relay beats and takes calls, by the spec's layout."""
    return project / STATE_FOLDER / "control-pane" / "owner-calls" / stack_name(project, memory or project / MEMORY_FOLDER)


def lock_file(project: Path, memory: Path | None = None) -> Path:
    """Where this stack's `harness web` holds its lock: beside the state folder, in a folder no container mounts."""
    return project / ".harness" / "control-pane-locks" / f"{stack_name(project, memory or project / MEMORY_FOLDER)}.lock"


class HostProcess:
    """A process a test started, in a session of its own, with its output kept; `stop` ends its whole group."""

    def __init__(self, argv: Sequence[str], cwd: Path, environ: Mapping[str, str]) -> None:
        self.process = subprocess.Popen(
            list(argv), cwd=cwd, env=dict(environ), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, start_new_session=True,
        )
        self.lines: list[str] = []
        self.lines_guard = threading.Lock()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self) -> None:
        for line in self.process.stdout:
            with self.lines_guard:
                self.lines.append(line.rstrip("\n"))

    def output(self) -> str:
        with self.lines_guard:
            return "\n".join(self.lines)

    def wait_until_ended(self, timeout: float = STOP_SECONDS) -> int:
        """The exit code, once the process has ended and its last line has been read."""
        exit_code = self.process.wait(timeout)
        self.reader.join(timeout)
        return exit_code

    def wait_until_answers(self, port: int, path: str, host: str, timeout: float) -> None:
        def answers() -> bool:
            if self.process.poll() is not None:
                raise AssertionError(f"the process ended ({self.process.returncode}) before it answered:\n{self.output()}")
            try:
                return fetch(port, path, host).status == 200
            except OSError:
                return False

        wait_until(answers, timeout, f"{path} answering on port {port}")

    def stop(self) -> None:
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGTERM)
            try:
                self.process.wait(STOP_SECONDS)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)
                self.process.wait()


def uvicorn_argv(api_port: int) -> list[str]:
    """The command line compose gives `api`, on the loopback instead of every interface because no container is in the way."""
    return [sys.executable, "-m", "uvicorn", "--factory", "harness_control_plane.serve:app", "--host", LOOPBACK,
            "--port", str(api_port), "--no-proxy-headers", "--no-access-log", "--log-level", "warning"]


def api_environ(project: Path, home: str, web_port: int, api_port: int, calls: Path) -> dict[str, str]:
    """The variables compose sets in `api`, with `project`'s harness copy found through PYTHONPATH as in the container."""
    return {
        "PATH": os.environ["PATH"], "HOME": home, "PYTHONPATH": str(project / "harness" / "control_plane" / "src"),
        WEB_PORT_VARIABLE: str(web_port), API_PORT_VARIABLE: str(api_port), "HELM_CP_CALLS": str(calls),
        "HELM_CP_NAME": stack_name(project, project / MEMORY_FOLDER),
    }


def start_api(project: Path, home: str, web_port: int, api_port: int, calls: Path) -> HostProcess:
    """The API of `project`'s harness copy, started as compose starts it."""
    return HostProcess(uvicorn_argv(api_port), project, api_environ(project, home, web_port, api_port, calls))


def start_vite(web_folder: Path, home: str, web_port: int, api_origin: str) -> HostProcess:
    """Vite as `web` runs it: the same entry file with the variables compose sets, on the loopback."""
    environ = {"PATH": os.environ["PATH"], "HOME": home, "HELM_WEB_HOST": LOOPBACK, WEB_PORT_VARIABLE: str(web_port),
               "HELM_CP_API_ORIGIN": api_origin}
    return HostProcess(["node", "node_modules/vite/bin/vite.js"], web_folder, environ)


class HostPane:
    """The API and the front end of `project`, each started as its container starts it, on two free ports of their own.

    With `relay=True` an `OwnerRelay` beats and answers in a thread on the pane's calls folder, as `harness web` does for a running stack."""

    def __init__(self, project: Path, home: str, relay: bool = False) -> None:
        self.web_port, self.api_port = free_ports(2)
        self.calls = calls_folder(project)
        (project / STATE_FOLDER).mkdir(parents=True, exist_ok=True)  # a fresh project has none, and compose mounts it
        self.stop_relay = threading.Event()
        self.relay = OwnerRelay(project / STATE_FOLDER, self.calls, project / MEMORY_FOLDER,
                                project / "harness" / "bin" / "harness.py") if relay else None
        self.relay_thread: threading.Thread | None = None
        if self.relay is not None:
            self.relay.clear()
            self.relay_thread = threading.Thread(target=self._serve_calls, daemon=True)
            self.relay_thread.start()
        self.api = start_api(project, home, self.web_port, self.api_port, self.calls)
        self.web = start_vite(project / WEB_FOLDER, home, self.web_port, f"http://{LOOPBACK}:{self.api_port}")

    def _serve_calls(self) -> None:
        while not self.stop_relay.wait(RELAY_POLL_SECONDS):
            self.relay.beat()
            self.relay.serve_once()

    def wait_until_served(self) -> None:
        self.api.wait_until_answers(self.api_port, "/api/memory", f"{LOOPBACK}:{self.web_port}", PAGE_SECONDS)
        self.web.wait_until_answers(self.web_port, "/", f"{LOOPBACK}:{self.web_port}", PAGE_SECONDS)

    def stop(self) -> None:
        self.stop_relay.set()
        if self.relay_thread is not None:
            self.relay_thread.join(STOP_SECONDS)
            self.relay.close()
        self.web.stop()
        self.api.stop()
