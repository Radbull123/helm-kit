"""The gates every owner route depends on: without an owner key FastAPI's 405 for a write and a 404 for unlock, else the desk's checks."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request
from starlette.status import HTTP_404_NOT_FOUND, HTTP_405_METHOD_NOT_ALLOWED

from harness_control_plane.owner.desk import OwnerDesk, OwnerRequest
from harness_control_plane.owner.sessions import OwnerSession
from harness_control_plane.web.services import services_of

ALLOWED_METHODS = "GET"
HOST_HEADER = "host"


def desk_of(request: Request) -> OwnerDesk | None:
    return services_of(request).desk


def session_of(request: Request, desk: OwnerDesk) -> OwnerSession | None:
    """The login this request's cookie names on the host it came to, if any."""
    return desk.session(request.cookies.get(desk.cookie_name(), ""), request.headers.get(HOST_HEADER, ""))


def writes_off() -> HTTPException:
    return HTTPException(status_code=HTTP_405_METHOD_NOT_ALLOWED, detail="writes are not enabled", headers={"Allow": ALLOWED_METHODS})


def require_desk(request: Request) -> OwnerDesk:
    """Without an owner key the unlock route does not exist."""
    desk = desk_of(request)
    if desk is None:
        raise HTTPException(status_code=HTTP_404_NOT_FOUND)
    return desk


async def write_gate(request: Request) -> OwnerRequest:
    """The transport checks and the session cookie before the body is read, then the form and its CSRF token."""
    desk = desk_of(request)
    if desk is None:
        raise writes_off()
    route = request.url.path
    desk.check_transport(route, request.headers)
    session = desk.logged_in(route, session_of(request, desk))
    return desk.admit(route, session, await request.body())


async def unlock_gate(request: Request) -> str:
    desk = require_desk(request)
    route = request.url.path
    desk.check_transport(route, request.headers)
    return desk.typed_code(route, await request.body())


OwnerRequestDep = Annotated[OwnerRequest, Depends(write_gate)]
TypedCodeDep = Annotated[str, Depends(unlock_gate)]
DeskDep = Annotated[OwnerDesk, Depends(require_desk)]
