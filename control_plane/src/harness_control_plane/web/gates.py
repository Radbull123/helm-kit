"""Pure ASGI gates in front of FastAPI: reduce the path to today's segment form, and refuse a Host that is not local with the public port."""

from __future__ import annotations

from starlette.types import ASGIApp, Receive, Scope, Send

from harness_control_plane.api.envelope import EnvelopeResponse, error
from harness_control_plane.origin import PublicOrigin

HOST_HEADER = b"host"
FORBIDDEN_HOST = "forbidden host"
HTTP_FORBIDDEN = 403


def segments_of(path: str) -> str:
    return "/" + "/".join(segment for segment in path.split("/") if segment)


class PathNormaliser:
    """`/board/team/` and `//board//team` become `/board/team`, so a trailing slash never redirects."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            scope = {**scope, "path": segments_of(scope["path"])}
        await self.app(scope, receive, send)


class HostGate:
    """Refuses DNS rebinding: a page on another site that resolves to 127.0.0.1 still sends its own Host; helm-cp.localhost is the owner host.

    The port compared is the one the browser opens, never the socket's own: behind Vite's proxy the two differ.
    """

    def __init__(self, app: ASGIApp, origin: PublicOrigin) -> None:
        self.app = app
        self.origin = origin

    def host_is_local(self, scope: Scope) -> bool:
        sent_host = next((value.decode("latin-1") for name, value in scope["headers"] if name == HOST_HEADER), "")
        return sent_host in self.origin.allowed_hosts()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not self.host_is_local(scope):
            refusal = EnvelopeResponse(error(FORBIDDEN_HOST), status_code=HTTP_FORBIDDEN)
            await refusal(scope, receive, send)
            return
        await self.app(scope, receive, send)
