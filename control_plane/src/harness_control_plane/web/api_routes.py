"""The JSON views the front end reads: one short function per path, each declaring the envelope of its view."""

from __future__ import annotations

from functools import partial
from typing import Any

from fastapi import APIRouter, Depends

from harness_control_plane.api.envelope import Envelope, ErrorEnvelope, api_reply_headers
from harness_control_plane.views.board import BoardView, board_view
from harness_control_plane.views.decisions import DecisionsView, decisions_view
from harness_control_plane.views.home import HomeView, home_view
from harness_control_plane.views.questions import QuestionsView, questions_view
from harness_control_plane.views.record import RecordView, record_view
from harness_control_plane.views.search import SearchView, search_view
from harness_control_plane.views.waiting import WaitingView, waiting_view
from harness_control_plane.web.dependencies import served_envelope
from harness_control_plane.web.errors import HTTP_NOT_FOUND, HTTP_SERVER_ERROR, HTTP_UNPROCESSABLE
from harness_control_plane.web.list_queries import BoardQueryDep, DecisionsQueryDep, QuestionsQueryDep, SearchQueryDep, WaitingQueryDep
from harness_control_plane.web.services import ServicesDep

# Declaring 422 makes OpenAPI show the envelope the validation handler sends, in place of FastAPI's HTTPValidationError.
ERROR_STATUSES = (HTTP_NOT_FOUND, HTTP_UNPROCESSABLE, HTTP_SERVER_ERROR)

api_router = APIRouter(prefix="/api", dependencies=[Depends(api_reply_headers)],
                       responses={status: {"model": ErrorEnvelope} for status in ERROR_STATUSES})


@api_router.get("/home", response_model=Envelope[HomeView])
def home(services: ServicesDep) -> Envelope[Any]:
    return served_envelope(services, home_view)


@api_router.get("/modules/{module}/board", response_model=Envelope[BoardView])
def board(services: ServicesDep, module: str, query: BoardQueryDep) -> Envelope[Any]:
    return served_envelope(services, partial(board_view, module=module, query=query))


@api_router.get("/record/{record_id}", response_model=Envelope[RecordView])
def record(services: ServicesDep, record_id: str) -> Envelope[Any]:
    return served_envelope(services, partial(record_view, record_id=record_id))


@api_router.get("/questions", response_model=Envelope[QuestionsView])
def questions(services: ServicesDep, query: QuestionsQueryDep) -> Envelope[Any]:
    return served_envelope(services, partial(questions_view, query=query))


@api_router.get("/decisions", response_model=Envelope[DecisionsView])
def decisions(services: ServicesDep, query: DecisionsQueryDep) -> Envelope[Any]:
    return served_envelope(services, partial(decisions_view, query=query))


@api_router.get("/search", response_model=Envelope[SearchView])
def search(services: ServicesDep, query: SearchQueryDep) -> Envelope[Any]:
    return served_envelope(services, partial(search_view, query=query))


@api_router.get("/waiting", response_model=Envelope[WaitingView])
def waiting(services: ServicesDep, query: WaitingQueryDep) -> Envelope[Any]:
    return served_envelope(services, partial(waiting_view, query=query))
