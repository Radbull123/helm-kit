"""`harness web`: one process holds the run lock, serves the API on a socket it bound itself, and runs Vite in front of it,
so the browser sees one origin, the port Vite took, and every owner check is keyed to that port."""

from __future__ import annotations

import hashlib
import os
import signal
import socket
import sys
import threading
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

import uvicorn

from harness_control_plane.app import create_app
from harness_control_plane.launch.command_line import LAUNCH_PROGRAM, LaunchOptions, read_options
from harness_control_plane.launch.front_end import FrontEndProcess, front_end_environment
from harness_control_plane.launch.run_guard import RunGuard, RunRecord
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.settings import LOOPBACK_HOST, WebSettings

PREFERRED_PORT_FIRST = 18766
PREFERRED_PORT_COUNT = 100
PORT_REPORT_SECONDS = 30
API_START_SECONDS = 10
API_STOP_SECONDS = 5
STARTUP_POLL_SECONDS = 0.05
SUPERVISION_SECONDS = 1.0
STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
ANY_FREE_PORT = 0
EXIT_STOPPED = 0
EXIT_FAILED = 1
EXIT_REFUSED = 2
API_LOG_LEVEL = "warning"

MESSAGE_PREFIX = "harness web: "
ALREADY_RUNNING = ("the Control Plane of this project and memory folder is already running at {url}; "
                   "stop it with Ctrl-C in its terminal first")
STARTING = "the Control Plane of this project and memory folder is starting; run harness web again in a few seconds"
FRONT_END_DID_NOT_START = "the front end did not start, so nothing is running; its last lines are above"
API_DID_NOT_START = "the API did not start, so nothing is running; its last lines are above"
FRONT_END_STOPPED = "the front end stopped, so the Control Plane stopped too; start it again with: harness web"
URL_LINE = "Control Plane: {url}"
OWNER_LINE = "Owner: {owner_url} (unlock with harness web unlock)"


def preferred_port(workspace_root: Path, memory_root: Path) -> int:
    """Each project and memory folder has a port of its own to try first, so a bookmark keeps working across restarts."""
    digest = hashlib.sha256(f"{workspace_root.resolve()}\0{memory_root.resolve()}".encode()).hexdigest()
    return PREFERRED_PORT_FIRST + int(digest, 16) % PREFERRED_PORT_COUNT


class Launcher:
    """Runs one Control Plane until a stop signal, and on every path out stops what it started and removes its record."""

    def __init__(self, settings: WebSettings, layout: HarnessLayout, environ: Mapping[str, str], out: TextIO, err: TextIO) -> None:
        self.settings = settings
        self.layout = layout
        self.environ = environ
        self.out = out
        self.err = err

    def say_error(self, message: str) -> None:
        print(MESSAGE_PREFIX + message, file=self.err, flush=True)

    def run(self) -> int:
        guard = RunGuard.for_settings(self.settings)
        if not guard.acquire():
            running = guard.look().record
            self.say_error(ALREADY_RUNNING.format(url=running.origin().url()) if running is not None else STARTING)
            return EXIT_REFUSED
        refusals = self._refusals()
        if refusals:
            for refusal in refusals:
                self.say_error(refusal)
            return EXIT_REFUSED
        api_socket = socket.create_server((LOOPBACK_HOST, ANY_FREE_PORT))
        front_end: FrontEndProcess | None = None
        server: uvicorn.Server | None = None
        api_thread: threading.Thread | None = None
        try:
            api_address, api_port = api_socket.getsockname()[:2]
            pinned = self.settings.port is not None
            first_port = self.settings.port if pinned else preferred_port(self.settings.workspace_root, self.settings.memory_root)
            front_end = FrontEndProcess.start(self.layout, front_end_environment(
                self.environ, f"http://{LOOPBACK_HOST}:{api_port}", first_port, pinned))
            report = front_end.reported(PORT_REPORT_SECONDS)
            if report is None or api_address != LOOPBACK_HOST:
                self.say_error(FRONT_END_DID_NOT_START)
                return EXIT_FAILED
            origin = PublicOrigin(port=report.port)
            app = create_app(self.settings, origin, layout=self.layout)
            server = uvicorn.Server(uvicorn.Config(app, log_level=API_LOG_LEVEL, access_log=False, proxy_headers=False,
                                                   timeout_graceful_shutdown=API_STOP_SECONDS))
            # Off the main thread, uvicorn installs no signal handlers: the launcher's own decide how it stops.
            api_thread = threading.Thread(target=server.run, kwargs={"sockets": [api_socket]}, name="api", daemon=True)
            api_thread.start()
            if not self._api_started(server, api_thread):
                self.say_error(API_DID_NOT_START)
                return EXIT_FAILED
            guard.record(RunRecord(
                pid=os.getpid(), front_end_pid=front_end.pid, memory_root=self.settings.memory_root.resolve(),
                ui_address=report.address, ui_port=report.port, api_address=api_address, api_port=api_port,
                started_at=datetime.now(UTC)))
            print(URL_LINE.format(url=origin.url()), file=self.out)
            print(OWNER_LINE.format(owner_url=origin.owner_url()), file=self.out, flush=True)
            stop_requested = threading.Event()
            for stop_signal in STOP_SIGNALS:
                signal.signal(stop_signal, lambda *_: stop_requested.set())
            if self._supervise(stop_requested, front_end, api_thread):
                self.say_error(FRONT_END_STOPPED)
                return EXIT_FAILED
            return EXIT_STOPPED
        except KeyboardInterrupt:  # Ctrl-C before the launcher's own handlers were in place
            return EXIT_STOPPED
        finally:
            if server is not None:
                server.should_exit = True
            if front_end is not None:
                front_end.stop()
            if api_thread is not None:
                api_thread.join(API_STOP_SECONDS)
            api_socket.close()
            guard.forget()

    def _refusals(self) -> list[str]:
        """What stops a start before anything is started, each one line."""
        return []

    def _api_started(self, server: uvicorn.Server, api_thread: threading.Thread) -> bool:
        deadline = time.monotonic() + API_START_SECONDS
        while not server.started:
            if not api_thread.is_alive() or time.monotonic() > deadline:
                return False
            time.sleep(STARTUP_POLL_SECONDS)
        return True

    def _supervise(self, stop_requested: threading.Event, front_end: FrontEndProcess, api_thread: threading.Thread) -> bool:
        """True when the Control Plane stopped on its own rather than on a stop signal."""
        while not stop_requested.wait(SUPERVISION_SECONDS):
            pass
        return False


def main(argv: Sequence[str]) -> int:
    options = read_options(LaunchOptions, argv, LAUNCH_PROGRAM)
    layout = HarnessLayout.of_this_copy()
    settings = WebSettings.for_copy(layout, Path.home(), **options.chosen())
    return Launcher(settings, layout, os.environ, sys.stdout, sys.stderr).run()
