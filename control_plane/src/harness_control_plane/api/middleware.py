"""Pure ASGI gates in front of FastAPI: reduce the path to today's segment form, and refuse a Host that is not local with the public port."""

from __future__ import annotations

from collections.abc import Callable

from starlette.status import HTTP_403_FORBIDDEN
from starlette.types import ASGIApp, Receive, Scope, Send

from harness_control_plane.api.problems import problem_response
from harness_control_plane.origin import PublicOrigin

HOST_HEADER = b"host"


def segments_of(path: str) -> str:
    return "/" + "/".join(segment for segment in path.split("/") if segment)


class PathNormaliser:
    """`/api/tasks/` and `//api//tasks` become `/api/tasks`, so a trailing slash never redirects."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            scope = {**scope, "path": segments_of(scope["path"])}
        await self.app(scope, receive, send)


def host_is_local(scope: Scope, origin: PublicOrigin) -> bool:
    sent_host = next((value.decode("latin-1") for name, value in scope["headers"] if name == HOST_HEADER), "")
    return sent_host in origin.allowed_hosts()


class HostGate:
    """Refuses DNS rebinding: a page on another site that resolves to 127.0.0.1 still sends its own Host; helm-cp.localhost is the
    owner host; and every request while no launch runs, since nothing behind it could answer.

    The port compared is the one the browser opens, never the socket's own: behind Vite's proxy the two differ.
    """

    def __init__(self, app: ASGIApp, origin_of: Callable[[], PublicOrigin | None]) -> None:
        self.app = app
        self.origin_of = origin_of

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            origin = self.origin_of()
            if origin is None or not host_is_local(scope, origin):
                await problem_response(HTTP_403_FORBIDDEN)(scope, receive, send)
                return
        await self.app(scope, receive, send)
