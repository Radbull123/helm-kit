"""`harness web check`: helm-kit must know the pane can serve before it says so, and must leave nothing running.

The app is started in this process through the ASGI protocol and asked for its home page once, so the whole pane
answers (settings, memory, app, lifespan, gates, a page) and no port is bound, no thread outlives the call.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import FastAPI

CAN_SERVE = "control plane: can serve"
CANNOT_SERVE = "control plane: cannot serve: {reason}"
HOME_PATH = "/"
HTTP_OK = 200
VALUE_ERROR_PREFIX = "Value error, "
ASGI = {"version": "3.0"}
STARTUP_FAILED = "lifespan.startup.failed"
ERROR_SEPARATOR = "; "
START_UP_FAILED = "its start-up failed"
NO_ANSWER = "its home page sent no answer"
NOT_OK = "its home page answered {status}"


class StartUpFailed(RuntimeError):
    """The app's lifespan failed to start; the message is the error it ended with, already one line."""


def build_app() -> FastAPI:
    """The app as a start would serve it, at the port the start would try first; nothing binds that port here."""
    # Imported here, not at the top, so that a Control Plane missing a library says so instead of a traceback.
    import uvicorn  # noqa: F401 - the server `harness web` starts; a pane without it cannot serve

    from harness_control_plane.app import create_app
    from harness_control_plane.launch.launcher import preferred_port
    from harness_control_plane.layout import HarnessLayout
    from harness_control_plane.origin import PublicOrigin
    from harness_control_plane.settings import WebSettings

    layout = HarnessLayout.of_this_copy()
    settings = WebSettings.for_copy(layout, Path.home())
    first_port = settings.port if settings.port is not None else preferred_port(settings.workspace_root, settings.memory_root)
    return create_app(settings, PublicOrigin(port=first_port), layout=layout)


async def home_status(app: FastAPI) -> int:
    """The status of one `GET HOME_PATH` served to the app itself, between its lifespan's startup and shutdown."""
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
    services = app.state.services
    host, port = services.settings.host, services.origin.port
    scope = {"type": "http", "asgi": ASGI, "http_version": "1.1", "method": "GET", "scheme": "http", "path": HOME_PATH,
             "raw_path": HOME_PATH.encode(), "query_string": b"", "root_path": "", "state": {},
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
    """One line: a refused setting as the setting's own sentence, anything else as its type and first line."""
    if isinstance(error, StartUpFailed):
        return str(error)
    pydantic = sys.modules.get("pydantic")
    if pydantic is not None and isinstance(error, pydantic.ValidationError):
        return ERROR_SEPARATOR.join(detail["msg"].removeprefix(VALUE_ERROR_PREFIX) for detail in error.errors())
    return f"{type(error).__name__}: {(str(error).splitlines() or [''])[0]}"


def main() -> int:
    """Print the one line and return the exit code; whatever stops the pane is the answer, so this never raises."""
    try:
        status = asyncio.run(home_status(build_app()))
    except Exception as error:  # noqa: BLE001 - whatever stops the pane is the answer, never a traceback
        print(CANNOT_SERVE.format(reason=failure_reason(error)))
        return 1
    if status != HTTP_OK:
        print(CANNOT_SERVE.format(reason=NOT_OK.format(status=status)))
        return 1
    print(CAN_SERVE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
