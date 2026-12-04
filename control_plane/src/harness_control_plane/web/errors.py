"""Turns a missing view, an unknown path, a refused request, an owner refusal and a crash into replies: the one problem body under /api/, the framed page elsewhere."""

from __future__ import annotations

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.status import HTTP_404_NOT_FOUND, HTTP_422_UNPROCESSABLE_CONTENT, HTTP_500_INTERNAL_SERVER_ERROR

from harness_control_plane.api.problems import problem_response
from harness_control_plane.contract import PAGE_SECURITY_HEADERS
from harness_control_plane.memory.cache import IndexCache
from harness_control_plane.owner.refusal import REFUSED_PREFIX, OwnerRefused
from harness_control_plane.screens import pages
from harness_control_plane.screens.pages import Drawn, PageDrawer
from harness_control_plane.screens.waiting import waiting_total
from harness_control_plane.web.responses import PageResponse

API_SEGMENT = "api"


class ViewNotFound(Exception):
    """A route matched but its screen has nothing to show (an unknown record or module)."""


def is_api_path(path: str) -> bool:
    return path.strip("/").split("/", 1)[0] == API_SEGMENT


def framed_page(request: Request, drawn: Drawn, modules: list[str] | None, status_code: int) -> Response:
    """The error page inside the usual frame; `modules` of None means every module the cache knows (and the waiting count with it)."""
    cache: IndexCache = request.app.state.cache
    drawer: PageDrawer = request.app.state.drawer
    if modules is None:
        index = cache.current()
        return PageResponse(drawer.frame(drawn, index.modules, cache.loaded_at, waiting_total(index), cache.failure_note()), status_code=status_code)
    return PageResponse(drawer.frame(drawn, modules, cache.loaded_at, failure_note=cache.failure_note()), status_code=status_code)


def not_found(request: Request) -> Response:
    if is_api_path(request.url.path):
        return problem_response(HTTP_404_NOT_FOUND)
    return framed_page(request, pages.NOT_FOUND, None, HTTP_404_NOT_FOUND)


def server_error(request: Request, error: Exception) -> Response:
    """No traceback or message reaches the reply; the server log keeps it."""
    if is_api_path(request.url.path):
        return problem_response(HTTP_500_INTERNAL_SERVER_ERROR)
    return framed_page(request, pages.SERVER_ERROR, [], HTTP_500_INTERNAL_SERVER_ERROR)


async def http_error(request: Request, error: HTTPException) -> Response:
    """Under /api every status is a problem, a 405's Allow kept; elsewhere a 404 is the framed page and the rest FastAPI's."""
    if is_api_path(request.url.path):
        return problem_response(error.status_code, error.headers)
    if error.status_code == HTTP_404_NOT_FOUND:
        return not_found(request)
    return await http_exception_handler(request, error)


async def invalid_request(request: Request, error: RequestValidationError) -> Response:
    if is_api_path(request.url.path):
        return problem_response(HTTP_422_UNPROCESSABLE_CONTENT)
    return await request_validation_exception_handler(request, error)


async def owner_refused(request: Request, error: OwnerRefused) -> Response:
    """Under /api the problem names the check that refused; a page answers as it always has, `refused: <reason>` with the page headers."""
    refusal = error.refusal
    if is_api_path(request.url.path):
        return problem_response(refusal.status_code, reason=refusal.reason)
    return await http_exception_handler(request, HTTPException(refusal.status_code, REFUSED_PREFIX + refusal.reason, PAGE_SECURITY_HEADERS))


def view_not_found(request: Request, error: ViewNotFound) -> Response:
    return not_found(request)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, http_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, invalid_request)  # type: ignore[arg-type]
    app.add_exception_handler(OwnerRefused, owner_refused)  # type: ignore[arg-type]
    app.add_exception_handler(ViewNotFound, view_not_found)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, server_error)
