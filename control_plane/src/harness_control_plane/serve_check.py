"""`harness web check`: helm-kit must know the Control Plane can serve before it says so, and must leave nothing running.

The app is started in this process through the ASGI protocol and asked for its memory read once, so the API answers
(settings, memory, app, lifespan, gates, a reply) and no port is bound, no thread outlives the call. Compose is then asked
to render the stack, which needs no daemon and starts nothing.
"""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from pydantic import ConfigDict

from harness_control_plane.launch.command_line import LEGACY_PORT_IN_FILE, is_legacy_port_in_file
from harness_control_plane.launch.compose import ComposeCommand, ProjectMounts, mount_refusals
from harness_control_plane.launch.docker import cli_problem, run_tool
from harness_control_plane.launch.ports import LaunchPorts
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.models import FrozenModel
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.settings import LOOPBACK_HOST, SettingsFileUnreadable, WebSettings, setting_reason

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
COMPOSE_DOES_NOT_RENDER = "the compose file does not render for this project ({detail})"

AsgiMessage = dict[str, Any]
# Typed as the protocol, not as FastAPI, so this module loads, and answers, in a Control Plane missing FastAPI.
AsgiApp = Callable[
    [AsgiMessage, Callable[[], Awaitable[AsgiMessage]], Callable[[AsgiMessage], Awaitable[None]]], Awaitable[None]
]


class ServeQuestion(FrozenModel):
    """The app as a start would serve it, the ports it would publish, and the copy and settings compose renders the stack for."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    app: AsgiApp
    origin: PublicOrigin
    layout: HarnessLayout
    settings: WebSettings
    ports: LaunchPorts


class StartUpFailed(RuntimeError):
    """The app's lifespan failed to start; the message is the error it ended with, already one line."""


def build_app() -> ServeQuestion:
    """The app as a start would serve it, at the port a start would publish first; nothing binds that port here."""
    # Imported here, not at the top, so that a Control Plane missing a library says so instead of a traceback.
    import uvicorn  # noqa: F401 - the server `harness web` starts; a pane without it cannot serve

    from harness_control_plane.app import create_app

    layout = HarnessLayout.of_this_copy()
    settings = WebSettings.for_copy(layout, Path.home())
    ports = LaunchPorts()
    origin = PublicOrigin(port=ports.web_port)
    return ServeQuestion(app=create_app(settings, origin), origin=origin, layout=layout, settings=settings,
                         ports=ports)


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
        return ERROR_SEPARATOR.join(LEGACY_PORT_IN_FILE if is_legacy_port_in_file(detail) else setting_reason(detail)
                                    for detail in error.errors())
    return f"{type(error).__name__}: {(str(error).splitlines() or [''])[0]}"


def cannot_serve_reason() -> str | None:
    """The first reason found among the checks that need no daemon, in the order a start meets them: the API's memory read,
    the mounts, Docker's CLI and the compose file. None means those pass; a start also asks the daemon, the ports and the lock."""
    question = build_app()
    status = asyncio.run(memory_read_status(question))
    if status != HTTP_OK:
        return NOT_OK.format(status=status)
    return compose_render_problem(question)


def compose_render_problem(question: ServeQuestion) -> str | None:
    """Why compose cannot render this project's stack, or None when it can; no daemon is asked."""
    mounts = ProjectMounts.of(question.settings, question.layout)
    if refusals := mount_refusals(mounts, question.settings):
        return ERROR_SEPARATOR.join(refusals)
    if (cli_missing := cli_problem(os.environ)) is not None:
        return cli_missing
    command = ComposeCommand(mounts=mounts, ports=question.ports, uid=os.getuid(), gid=os.getgid())
    rendered = run_tool(command.words("config", "--quiet"), command.environment(os.environ), cwd=command.compose_folder)
    if rendered.exit_code == 0:
        return None
    return COMPOSE_DOES_NOT_RENDER.format(detail=rendered.detail)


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
