"""Turns an unknown path, a refused request, an owner refusal, a digest harness cannot read and a crash into the one problem body,
on every path: the server draws no page, so nothing it answers is HTML."""

from __future__ import annotations

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.status import HTTP_422_UNPROCESSABLE_CONTENT, HTTP_500_INTERNAL_SERVER_ERROR, HTTP_503_SERVICE_UNAVAILABLE

from harness_control_plane.api.problems import problem_response
from harness_control_plane.owner.refusal import OwnerRefused
from harness_control_plane.services.digest_port import DigestUnreadable


async def http_error(request: Request, error: HTTPException) -> Response:
    """A 405 keeps its Allow."""
    return problem_response(error.status_code, error.headers)


async def invalid_request(request: Request, error: RequestValidationError) -> Response:
    return problem_response(HTTP_422_UNPROCESSABLE_CONTENT)


async def owner_refused(request: Request, error: OwnerRefused) -> Response:
    """The problem names the check that refused."""
    refusal = error.refusal
    return problem_response(refusal.status_code, reason=refusal.reason, detail=refusal.detail)


async def digest_unreadable(request: Request, error: DigestUnreadable) -> Response:
    """The problem's detail names the command that shows why."""
    return problem_response(HTTP_503_SERVICE_UNAVAILABLE, detail=error.detail)


def server_error(request: Request, error: Exception) -> Response:
    """No traceback or message reaches the reply; the server log keeps it."""
    return problem_response(HTTP_500_INTERNAL_SERVER_ERROR)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, http_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, invalid_request)  # type: ignore[arg-type]
    app.add_exception_handler(OwnerRefused, owner_refused)  # type: ignore[arg-type]
    app.add_exception_handler(DigestUnreadable, digest_unreadable)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, server_error)
