"""Turns a missing view, an unknown path, a refused or invalid request and a crash into an error envelope: the API serves nothing else."""

from __future__ import annotations

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.status import HTTP_404_NOT_FOUND, HTTP_422_UNPROCESSABLE_CONTENT, HTTP_500_INTERNAL_SERVER_ERROR

from harness_control_plane.api.envelope import NOT_FOUND, EnvelopeResponse, error
from harness_control_plane.owner.refusal import REFUSED_PREFIX, OwnerRefused

SERVER_ERROR_MESSAGE = "server error"
INVALID_REQUEST_MESSAGE = "invalid request"


class ViewNotFound(Exception):
    """A route matched but its view has nothing to show (an unknown record or module)."""


def not_found(request: Request, failure: Exception) -> Response:
    return EnvelopeResponse(error(NOT_FOUND), status_code=HTTP_404_NOT_FOUND)


def server_error(request: Request, failure: Exception) -> Response:
    return EnvelopeResponse(error(SERVER_ERROR_MESSAGE), status_code=HTTP_500_INTERNAL_SERVER_ERROR)


async def http_error(request: Request, failure: HTTPException) -> Response:
    """A 404 says `not found`; any other status carries its own detail and headers, such as a 405's Allow."""
    if failure.status_code == HTTP_404_NOT_FOUND:
        return not_found(request, failure)
    return EnvelopeResponse(error(failure.detail), status_code=failure.status_code, headers=failure.headers)


def owner_refused(request: Request, failure: OwnerRefused) -> Response:
    """The desk already left the attempt's log line; the reply names the refusal the same way."""
    return EnvelopeResponse(error(f"{REFUSED_PREFIX}{failure.refusal.reason}"), status_code=failure.refusal.status_code)


async def invalid_request(request: Request, failure: RequestValidationError) -> Response:
    return EnvelopeResponse(error(INVALID_REQUEST_MESSAGE), status_code=HTTP_422_UNPROCESSABLE_CONTENT)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, http_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, invalid_request)  # type: ignore[arg-type]
    app.add_exception_handler(ViewNotFound, not_found)
    app.add_exception_handler(OwnerRefused, owner_refused)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, server_error)
