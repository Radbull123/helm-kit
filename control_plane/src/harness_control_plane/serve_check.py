"""`harness web check`: helm-kit must know the Control Plane can serve before it says so, and must leave nothing running.

The app is started in this process through the ASGI protocol and asked for its memory read once, so the API answers
(settings, memory, app, lifespan, gates, a reply) and no port is bound, no thread outlives the call.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Any

from pydantic import ConfigDict

from harness_control_plane.launch.front_end import FRONT_END_INSTALL, NODE_PROGRAM, base_environment, front_end_problems
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.models import FrozenModel
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.settings import LOOPBACK_HOST, SettingsFileUnreadable, setting_reason

CAN_SERVE = "control plane: can serve"
CANNOT_SERVE = "control plane: cannot serve: {reason}"
MEMORY_READ_PATH = "/api/memory"
HTTP_OK = 200
ASGI = {"version": "3.0"}
STARTUP_FAILED = "lifespan.startup.failed"
ERROR_SEPARATOR = "; "
START_UP_FAILED = "its start-up failed"
SEE_THE_API_ERROR = "run harness web and open its address to see the API's error in that terminal"
NO_ANSWER = f"GET {MEMORY_READ_PATH} sent no answer; {SEE_THE_API_ERROR}"
NOT_OK = f"GET {MEMORY_READ_PATH} answered {{status}}; {SEE_THE_API_ERROR}"

CONFIG_LOAD_SECONDS = 10
CONFIG_FILE = "vite.config.ts"
# Vite's own loader imports the config and every plugin it names, binding no port: what a start loads first.
CONFIG_LOAD_SCRIPT = (
    f"import {{ loadConfigFromFile }} from 'vite'; "
    f"await loadConfigFromFile({{ command: 'serve', mode: 'development' }}, '{CONFIG_FILE}');"
)
FRONT_END_DOES_NOT_RUN = (
    "the Control Plane's front end does not run: its configuration did not load ({outcome}); reinstall it with: "
    + FRONT_END_INSTALL
)
CONFIG_EXITED = "exited {code}"
CONFIG_DID_NOT_FINISH = f"did not finish in {CONFIG_LOAD_SECONDS} s"

AsgiMessage = dict[str, Any]
# Typed as the protocol, not as FastAPI, so this module loads, and answers, in a Control Plane missing FastAPI.
AsgiApp = Callable[
    [AsgiMessage, Callable[[], Awaitable[AsgiMessage]], Callable[[AsgiMessage], Awaitable[None]]], Awaitable[None]
]


class ServeQuestion(FrozenModel):
    """The app as a start would serve it, the port the browser would open, and the copy whose front end would run."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    app: AsgiApp
    origin: PublicOrigin
    layout: HarnessLayout


class StartUpFailed(RuntimeError):
    """The app's lifespan failed to start; the message is the error it ended with, already one line."""


def build_app() -> ServeQuestion:
    """The app as a start would serve it, at the port the start would try first; nothing binds that port here."""
    # Imported here, not at the top, so that a Control Plane missing a library says so instead of a traceback.
    import uvicorn  # noqa: F401 - the server `harness web` starts; a pane without it cannot serve

    from harness_control_plane.app import create_app
    from harness_control_plane.launch.ports import first_port
    from harness_control_plane.settings import WebSettings

    layout = HarnessLayout.of_this_copy()
    settings = WebSettings.for_copy(layout, Path.home())
    origin = PublicOrigin(port=first_port(settings))
    return ServeQuestion(app=create_app(settings, origin, layout=layout), origin=origin, layout=layout)


async def memory_read_status(question: ServeQuestion) -> int:
    """The status of one `GET MEMORY_READ_PATH` served to the app itself, between its lifespan's startup and shutdown."""
    app = question.app
    startup, events = asyncio.Queue(), asyncio.Queue()
    await startup.put({"type": "lifespan.startup"})
    lifespan = asyncio.create_task(app({"type": "lifespan", "asgi": ASGI, "state": {}}, startup.get, events.put))
    started = await events.get()
    if started["type"] == STARTUP_FAILED:
        await asyncio.gather(lifespan, return_exceptions=True)
        message = started.get("message", "").strip()
        raise StartUpFailed(message.splitlines()[-1] if message else START_UP_FAILED)  # the last line of a traceback names the error
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    # The Control Plane's HostGate refuses any Host that is not a loopback name with its public port.
    host, port = LOOPBACK_HOST, question.origin.port
    scope = {"type": "http", "asgi": ASGI, "http_version": "1.1", "method": "GET", "scheme": "http", "path": MEMORY_READ_PATH,
             "raw_path": MEMORY_READ_PATH.encode(), "query_string": b"", "root_path": "", "state": {},
             "headers": [(b"host", f"{host}:{port}".encode())], "client": (host, 0), "server": (host, port)}
    try:
        await app(scope, receive, send)
    finally:
        await startup.put({"type": "lifespan.shutdown"})
        await events.get()
        await lifespan
    answered = [message["status"] for message in sent if message["type"] == "http.response.start"]
    if not answered:
        raise RuntimeError(NO_ANSWER)
    return answered[0]


def failure_reason(error: Exception) -> str:
    """One line: a refused setting or settings file as its own sentence, anything else as its type and first line."""
    if isinstance(error, (StartUpFailed, SettingsFileUnreadable)):
        return str(error)
    pydantic = sys.modules.get("pydantic")
    if pydantic is not None and isinstance(error, pydantic.ValidationError):
        return ERROR_SEPARATOR.join(setting_reason(detail) for detail in error.errors())
    return f"{type(error).__name__}: {(str(error).splitlines() or [''])[0]}"


def config_problem(layout: HarnessLayout, environ: Mapping[str, str]) -> str | None:
    """Vite loads the front end's config once, as a start would, so a release missing a plugin is found before a start."""
    command = [NODE_PROGRAM, "--input-type=module", "-e", CONFIG_LOAD_SCRIPT]
    try:
        finished = subprocess.run(command, cwd=layout.web_folder, env=base_environment(environ), stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=CONFIG_LOAD_SECONDS)
    except subprocess.TimeoutExpired:
        outcome = CONFIG_DID_NOT_FINISH
    else:
        if finished.returncode == 0:
            return None
        outcome = CONFIG_EXITED.format(code=finished.returncode)
    return FRONT_END_DOES_NOT_RUN.format(outcome=outcome, web=layout.web_folder)


def cannot_serve_reason() -> str | None:
    """The first reason `harness web` would not serve, in the order a start meets them; None when it would."""
    question = build_app()
    status = asyncio.run(memory_read_status(question))
    if status != HTTP_OK:
        return NOT_OK.format(status=status)
    problems = front_end_problems(question.layout, os.environ)
    if problems:
        return problems[0]
    return config_problem(question.layout, os.environ)


def main() -> int:
    """Print the one line and return the exit code; whatever stops the Control Plane is the answer, so this never raises."""
    try:
        reason = cannot_serve_reason()
    except Exception as error:  # noqa: BLE001 - whatever stops the Control Plane is the answer, never a traceback
        reason = failure_reason(error)
    if reason is not None:
        print(CANNOT_SERVE.format(reason=reason))
        return 1
    print(CAN_SERVE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
