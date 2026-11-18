"""Turns a missing view, an unknown path, a request that fails validation and a crash into today's replies: an envelope under
/api/, the framed page or the framework's reply elsewhere."""

from __future__ import annotations

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.status import HTTP_404_NOT_FOUND, HTTP_422_UNPROCESSABLE_CONTENT, HTTP_500_INTERNAL_SERVER_ERROR

from harness_control_plane.api import envelope
from harness_control_plane.screens import pages
from harness_control_plane.screens.pages import Drawn
from harness_control_plane.web.responses import PageResponse
from harness_control_plane.web.services import services_of

API_SEGMENT = "api"
SERVER_ERROR_MESSAGE = "server error"
INVALID_REQUEST_MESSAGE = "invalid request"


class ViewNotFound(Exception):
    """A route matched but its screen has nothing to show (an unknown record or module)."""


def is_api_path(path: str) -> bool:
    return path.strip("/").split("/", 1)[0] == API_SEGMENT


def framed_page(request: Request, drawn: Drawn, modules: list[str] | None, status_code: int) -> Response:
    """The error page inside the usual frame; `modules` of None means every module the cache knows (and the waiting count with it).

    With `modules` given, the snapshot already held is drawn from: a server error must not set off a reload.
    """
    services = services_of(request)
    cache, drawer = services.cache, services.drawer
    if modules is None:
        snapshot = cache.current()
        return PageResponse(drawer.frame(drawn, snapshot.repository.modules, snapshot.loaded_at, len(snapshot.waiting), snapshot.failure_note()), status_code=status_code)
    held = cache.snapshot
    return PageResponse(drawer.frame(drawn, modules, held.loaded_at, failure_note=held.failure_note()), status_code=status_code)


def not_found(request: Request) -> Response:
    if is_api_path(request.url.path):
        return envelope.EnvelopeResponse(envelope.error(envelope.NOT_FOUND), status_code=HTTP_404_NOT_FOUND)
    return framed_page(request, pages.NOT_FOUND, None, HTTP_404_NOT_FOUND)


def server_error(request: Request, error: Exception) -> Response:
    if is_api_path(request.url.path):
        return envelope.EnvelopeResponse(envelope.error(SERVER_ERROR_MESSAGE), status_code=HTTP_500_INTERNAL_SERVER_ERROR)
    return framed_page(request, pages.SERVER_ERROR, [], HTTP_500_INTERNAL_SERVER_ERROR)


async def http_error(request: Request, error: HTTPException) -> Response:
    """A 404 gets today's page or envelope; any other status is an envelope under /api/ and the framework's reply elsewhere."""
    if error.status_code == HTTP_404_NOT_FOUND:
        return not_found(request)
    if is_api_path(request.url.path):
        return envelope.EnvelopeResponse(envelope.error(error.detail), status_code=error.status_code, headers=error.headers)
    return await http_exception_handler(request, error)


async def invalid_request(request: Request, error: RequestValidationError) -> Response:
    """An envelope under /api/, like every other /api error; FastAPI's own reply elsewhere."""
    if is_api_path(request.url.path):
        return envelope.EnvelopeResponse(envelope.error(INVALID_REQUEST_MESSAGE), status_code=HTTP_422_UNPROCESSABLE_CONTENT)
    return await request_validation_exception_handler(request, error)


def view_not_found(request: Request, error: ViewNotFound) -> Response:
    return not_found(request)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, http_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, invalid_request)  # type: ignore[arg-type]
    app.add_exception_handler(ViewNotFound, view_not_found)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, server_error)
