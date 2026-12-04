"""The processes a test starts on the host in place of the containers: the API as `uvicorn --factory` runs it in `api`, and, from the front-end tasks on, Vite as it runs in `web`.

Test infrastructure only: nothing in `bin/` or the package starts either this way."""

from __future__ import annotations

import hashlib
import os
import signal
import socket
import subprocess
import sys
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path

from control_plane.tests.control_plane_runs import LOOPBACK, MEMORY_FOLDER, STOP_SECONDS, fetch, wait_until

STACK_PREFIX = "helm-cp-"
STACK_DIGITS = 12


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


def stack_name(project: Path, memory: Path) -> str:
    """The spec's compose project name: helm-cp- and the first 12 hex digits of sha256(project NUL memory), both resolved."""
    digest = hashlib.sha256(f"{project.resolve()}\0{memory.resolve()}".encode()).hexdigest()
    return STACK_PREFIX + digest[:STACK_DIGITS]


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

    def wait_until_ended(self, timeout: float) -> int:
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
        "HELM_WEB_PORT": str(web_port), "HELM_API_PORT": str(api_port), "HELM_CP_CALLS": str(calls),
        "HELM_CP_NAME": stack_name(project, project / MEMORY_FOLDER),
    }


def start_api(project: Path, home: str, web_port: int, api_port: int, calls: Path) -> HostProcess:
    """The API of `project`'s harness copy, started as compose starts it."""
    return HostProcess(uvicorn_argv(api_port), project, api_environ(project, home, web_port, api_port, calls))
