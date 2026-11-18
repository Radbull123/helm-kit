"""`harness web`: one process holds the run lock, serves the API on a socket it bound itself, and runs Vite in front of it,
so the browser sees one origin, the port Vite took, and every owner check is keyed to that port."""

from __future__ import annotations

import os
import signal
import socket
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType
from typing import TextIO

import uvicorn
from pydantic import ValidationError

from harness_control_plane.app import create_app
from harness_control_plane.launch.command_line import LAUNCH_PROGRAM, LaunchOptions, read_options
from harness_control_plane.launch.front_end import FrontEndProcess, front_end_environment, front_end_problems
from harness_control_plane.launch.ports import first_port
from harness_control_plane.launch.run_guard import RunGuard, RunRecord
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.settings import (
    ENV_PREFIX,
    LOOPBACK_HOST,
    SettingsFileUnreadable,
    WebSettings,
    setting_reason,
)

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
LOCATION_SEPARATOR = "."
PORT_SETTING = "port"

MESSAGE_PREFIX = f"{LAUNCH_PROGRAM}: "
ALREADY_RUNNING = ("the Control Plane of this project and memory folder is already running at {url}; "
                   "stop it with Ctrl-C in its terminal first")
STARTING = "the Control Plane of this project and memory folder is starting; run harness web again in a few seconds"
FRONT_END_DID_NOT_START = "the front end did not start, so nothing is running; its last lines are above"
API_DID_NOT_START = "the API did not start, so nothing is running; its last lines are above"
FRONT_END_STOPPED = "the front end stopped, so the Control Plane stopped too; start it again with: harness web"
API_STOPPED = "the API stopped, so the Control Plane stopped too; its last lines are above; start it again with: harness web"
PORT_IN_USE = "port {port} is in use; {source} pins it: choose another port there, or remove it to take the next free one"
SETTINGS_FILE_PIN = "port in {settings_file}"
INVALID_SETTING = "{setting}: {reason}; harness web --help says what each option takes"
URL_LINE = "Control Plane: {url}"
OWNER_LINE = "Owner: {owner_url} (unlock with harness web unlock)"


class Launcher:
    """Runs one Control Plane until a stop signal, and on every path out stops what it started and removes its record."""

    def __init__(self, settings: WebSettings, options: LaunchOptions, layout: HarnessLayout, environ: Mapping[str, str],
                 out: TextIO, err: TextIO) -> None:
        self.settings = settings
        self.options = options
        self.layout = layout
        self.environ = environ
        self.out = out
        self.err = err

    def say_error(self, message: str) -> None:
        say_errors([message], self.err)

    def run(self) -> int:
        guard = RunGuard.for_settings(self.settings)
        if not guard.acquire():
            running = guard.look().record
            self.say_error(ALREADY_RUNNING.format(url=running.origin().url()) if running is not None else STARTING)
            return EXIT_REFUSED
        with ExitStack() as cleanup:
            cleanup.callback(guard.forget)
            try:
                # Until supervision starts, every stop signal is Ctrl-C, so the stack unwinds whatever has started.
                on_stop_signals(signal.default_int_handler)
                refusals = self._refusals()
                if refusals:
                    say_errors(refusals, self.err)
                    return EXIT_REFUSED
                return self._serve(guard, cleanup)
            except KeyboardInterrupt:  # a stop signal before supervision began
                return EXIT_STOPPED
            finally:
                on_stop_signals(signal.SIG_IGN)  # a second signal must not cut the stop short

    def _serve(self, guard: RunGuard, cleanup: ExitStack) -> int:
        """Each thing started is handed to `cleanup` as it starts, so every path out stops exactly what was started."""
        api_socket = cleanup.enter_context(socket.create_server((LOOPBACK_HOST, ANY_FREE_PORT)))
        api_address, api_port = api_socket.getsockname()[:2]
        front_end = FrontEndProcess.start(self.layout, front_end_environment(
            self.environ, f"http://{LOOPBACK_HOST}:{api_port}", first_port(self.settings), self.settings.port is not None))
        cleanup.callback(front_end.stop)
        report = front_end.reported(PORT_REPORT_SECONDS)
        if report is None:
            self.say_error(FRONT_END_DID_NOT_START)
            return EXIT_FAILED
        origin = PublicOrigin(port=report.port)
        app = create_app(self.settings, origin, layout=self.layout)
        server = uvicorn.Server(uvicorn.Config(app, log_level=API_LOG_LEVEL, access_log=False, proxy_headers=False,
                                               timeout_graceful_shutdown=API_STOP_SECONDS))
        # Off the main thread, uvicorn installs no signal handlers: the launcher's own decide how it stops.
        api_thread = threading.Thread(target=server.run, kwargs={"sockets": [api_socket]}, name="api", daemon=True)
        api_thread.start()
        cleanup.callback(self._stop_api, server, front_end, api_thread)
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
        on_stop_signals(lambda *_: stop_requested.set())
        stopped = supervise(stop_requested, front_end, api_thread)
        if stopped is not None:
            self.say_error(stopped)
            return EXIT_FAILED
        return EXIT_STOPPED

    def _refusals(self) -> list[str]:
        """What stops a start before anything is started, each one line."""
        refusals = front_end_problems(self.layout, self.environ)
        if self.settings.port is not None and not port_is_free(self.settings.port):
            # Only an option, a variable or the settings file pins a port.
            source = typed_as(PORT_SETTING, self.options, self.environ) or SETTINGS_FILE_PIN.format(
                settings_file=self.settings.settings_file)
            refusals.append(PORT_IN_USE.format(port=self.settings.port, source=source))
        return refusals

    def _stop_api(self, server: uvicorn.Server, front_end: FrontEndProcess, api_thread: threading.Thread) -> None:
        """The front end stops before the wait, so its proxied connections do not hold the API's graceful stop open."""
        server.should_exit = True
        front_end.stop()
        api_thread.join(API_STOP_SECONDS)

    def _api_started(self, server: uvicorn.Server, api_thread: threading.Thread) -> bool:
        deadline = time.monotonic() + API_START_SECONDS
        while not server.started:
            if not api_thread.is_alive() or time.monotonic() > deadline:
                return False
            time.sleep(STARTUP_POLL_SECONDS)
        return True


def supervise(stop_requested: threading.Event, front_end: FrontEndProcess, api_thread: threading.Thread) -> str | None:
    """What to say when the Control Plane stopped on its own; None when a stop signal ended it."""
    while not stop_requested.wait(SUPERVISION_SECONDS):
        if not front_end.alive():
            return FRONT_END_STOPPED
        if not api_thread.is_alive():
            return API_STOPPED
    return None


def say_errors(messages: Iterable[str], err: TextIO) -> None:
    for message in messages:
        print(MESSAGE_PREFIX + message, file=err, flush=True)


def on_stop_signals(handler: Callable[[int, FrameType | None], object] | int) -> None:
    for stop_signal in STOP_SIGNALS:
        signal.signal(stop_signal, handler)


def port_is_free(port: int) -> bool:
    """Bound the way Vite binds, with address reuse, so a port only a closing connection holds counts as free."""
    try:
        socket.create_server((LOOPBACK_HOST, port)).close()
    except OSError:
        return False
    return True


def typed_as(setting: str, options: LaunchOptions, environ: Mapping[str, str]) -> str | None:
    """The option or variable that chose `setting`, as the owner typed it; None when neither did."""
    variable = ENV_PREFIX + setting.upper()
    # pydantic-settings reads variables whatever their case.
    return options.option_for(setting) or next((variable for name in environ if name.upper() == variable), None)


def invalid_settings(error: ValidationError, options: LaunchOptions, environ: Mapping[str, str]) -> list[str]:
    """One line per refused setting, named as the owner typed it, else as the settings file names it."""
    return [INVALID_SETTING.format(
                setting=typed_as(str(detail["loc"][0]), options, environ)
                or LOCATION_SEPARATOR.join(str(part) for part in detail["loc"]),
                reason=setting_reason(detail))
            for detail in error.errors()]


def main(argv: Sequence[str]) -> int:
    options = read_options(LaunchOptions, argv, LAUNCH_PROGRAM)
    layout = HarnessLayout.of_this_copy()
    try:
        settings = WebSettings.for_copy(layout, Path.home(), **options.chosen())
    except ValidationError as error:
        say_errors(invalid_settings(error, options, os.environ), sys.stderr)
        return EXIT_REFUSED
    except SettingsFileUnreadable as error:
        say_errors([str(error)], sys.stderr)
        return EXIT_REFUSED
    return Launcher(settings, options, layout, os.environ, sys.stdout, sys.stderr).run()
