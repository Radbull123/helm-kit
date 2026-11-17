"""The JSON views the pane reads: one three-line function per path, every reply an EnvelopeResponse."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from harness_control_plane.contract import EnvelopeResponse
from harness_control_plane.screens.screens import ScreenArgs
from harness_control_plane.web.dependencies import QueryValues, WaitingTypes, serve_envelope

api_router = APIRouter(prefix="/api", default_response_class=EnvelopeResponse, include_in_schema=False)


@api_router.get("/home")
def home(request: Request) -> Response:
    return serve_envelope(request, "home", ScreenArgs(argument="", query={}))


@api_router.get("/board/{module}")
def board(request: Request, module: str, query: QueryValues) -> Response:
    return serve_envelope(request, "board", ScreenArgs(argument=module, query=query, shows_retired_by_default=True))


@api_router.get("/record/{record_id}")
def record(request: Request, record_id: str) -> Response:
    return serve_envelope(request, "record", ScreenArgs(argument=record_id, query={}))


@api_router.get("/questions")
def questions(request: Request, query: QueryValues) -> Response:
    return serve_envelope(request, "questions", ScreenArgs(argument="", query=query))


@api_router.get("/decisions")
def decisions(request: Request, query: QueryValues) -> Response:
    return serve_envelope(request, "decisions", ScreenArgs(argument="", query=query))


@api_router.get("/search")
def search(request: Request, query: QueryValues) -> Response:
    return serve_envelope(request, "search", ScreenArgs(argument="", query=query))


@api_router.get("/waiting")
def waiting(request: Request, types: WaitingTypes, query: QueryValues) -> Response:
    return serve_envelope(request, "waiting", ScreenArgs(argument="", query=query, choices=types))
