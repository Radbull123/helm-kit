"""The JSON views the front end reads: one three-line function per path, each declaring the envelope of its view."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from harness_control_plane.api.envelope import Envelope, ErrorEnvelope, api_reply_headers
from harness_control_plane.screens.screens import ScreenArgs
from harness_control_plane.views.board import BoardView
from harness_control_plane.views.decisions import DecisionsView
from harness_control_plane.views.home import HomeView
from harness_control_plane.views.questions import QuestionsView
from harness_control_plane.views.record import RecordView
from harness_control_plane.views.search import SearchView
from harness_control_plane.views.waiting import WaitingView
from harness_control_plane.web.dependencies import QueryValues, WaitingTypes, served_envelope
from harness_control_plane.web.errors import HTTP_NOT_FOUND, HTTP_SERVER_ERROR, HTTP_UNPROCESSABLE
from harness_control_plane.web.services import ServicesDep

# Declaring 422 makes OpenAPI show the envelope the validation handler sends, in place of FastAPI's HTTPValidationError.
ERROR_STATUSES = (HTTP_NOT_FOUND, HTTP_UNPROCESSABLE, HTTP_SERVER_ERROR)

api_router = APIRouter(prefix="/api", dependencies=[Depends(api_reply_headers)],
                       responses={status: {"model": ErrorEnvelope} for status in ERROR_STATUSES})


@api_router.get("/home", response_model=Envelope[HomeView])
def home(services: ServicesDep) -> Envelope[Any]:
    return served_envelope(services, "home", ScreenArgs(argument="", query={}))


@api_router.get("/board/{module}", response_model=Envelope[BoardView])
def board(services: ServicesDep, module: str, query: QueryValues) -> Envelope[Any]:
    return served_envelope(services, "board", ScreenArgs(argument=module, query=query, shows_retired_by_default=True))


@api_router.get("/record/{record_id}", response_model=Envelope[RecordView])
def record(services: ServicesDep, record_id: str) -> Envelope[Any]:
    return served_envelope(services, "record", ScreenArgs(argument=record_id, query={}))


@api_router.get("/questions", response_model=Envelope[QuestionsView])
def questions(services: ServicesDep, query: QueryValues) -> Envelope[Any]:
    return served_envelope(services, "questions", ScreenArgs(argument="", query=query))


@api_router.get("/decisions", response_model=Envelope[DecisionsView])
def decisions(services: ServicesDep, query: QueryValues) -> Envelope[Any]:
    return served_envelope(services, "decisions", ScreenArgs(argument="", query=query))


@api_router.get("/search", response_model=Envelope[SearchView])
def search(services: ServicesDep, query: QueryValues) -> Envelope[Any]:
    return served_envelope(services, "search", ScreenArgs(argument="", query=query))


@api_router.get("/waiting", response_model=Envelope[WaitingView])
def waiting(services: ServicesDep, types: WaitingTypes, query: QueryValues) -> Envelope[Any]:
    return served_envelope(services, "waiting", ScreenArgs(argument="", query=query, choices=types))
