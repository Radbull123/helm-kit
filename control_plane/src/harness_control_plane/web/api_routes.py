"""The JSON views the front end reads: one short function per path, each declaring the envelope of its view."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends
from starlette.responses import RedirectResponse
from starlette.status import HTTP_308_PERMANENT_REDIRECT, HTTP_404_NOT_FOUND, HTTP_422_UNPROCESSABLE_CONTENT, HTTP_500_INTERNAL_SERVER_ERROR

from harness_control_plane.api.envelope import API_REPLY_HEADERS, Envelope, ErrorEnvelope, api_reply_headers, envelope
from harness_control_plane.memory.graph import RELATION_OF_KIND
from harness_control_plane.memory.records import Kind, Record
from harness_control_plane.views.board import BoardView, board_view
from harness_control_plane.views.decisions import DecisionsView, decisions_view
from harness_control_plane.views.home import HomeView, home_view
from harness_control_plane.views.questions import QuestionsView, questions_view
from harness_control_plane.views.record import RecordView, record_view
from harness_control_plane.views.search import SearchView, search_view
from harness_control_plane.views.waiting import WaitingView, waiting_view
from harness_control_plane.web.dependencies import served_envelope
from harness_control_plane.web.errors import ViewNotFound
from harness_control_plane.web.list_queries import BoardQueryDep, DecisionsQueryDep, QuestionsQueryDep, SearchQueryDep, WaitingQueryDep
from harness_control_plane.web.services import Services, ServicesDep

# Declaring 422 makes OpenAPI show the envelope the validation handler sends, in place of FastAPI's HTTPValidationError.
ERROR_STATUSES = (HTTP_404_NOT_FOUND, HTTP_422_UNPROCESSABLE_CONTENT, HTTP_500_INTERNAL_SERVER_ERROR)
WRONG_KIND_REPLY: dict[int | str, dict[str, Any]] = {HTTP_308_PERMANENT_REDIRECT: {"description": "The record is of another kind; Location names its own collection."}}

api_router = APIRouter(prefix="/api", dependencies=[Depends(api_reply_headers)],
                       responses={status: {"model": ErrorEnvelope} for status in ERROR_STATUSES})


@api_router.get("/home", response_model=Envelope[HomeView])
def home(services: ServicesDep) -> Envelope[Any]:
    return served_envelope(services, home_view)


@api_router.get("/modules/{module}/board", response_model=Envelope[BoardView])
def board(services: ServicesDep, module: str, query: BoardQueryDep) -> Envelope[Any]:
    return served_envelope(services, partial(board_view, module=module, query=query))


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


def own_record_path(found: Record) -> str:
    """Both parts come from the record the server holds; the asked path only chose it, so it never reaches the header."""
    return f"/api/{RELATION_OF_KIND[found.kind]}/{quote(found.id, safe='')}"


def record_route(kind: Kind) -> Callable[[Services, str], Envelope[Any] | RedirectResponse]:
    def record(services: ServicesDep, record_id: str) -> Envelope[Any] | RedirectResponse:
        """A Response returned from a route skips the router's dependencies, so the 308 carries the /api headers itself."""
        snapshot = services.cache.current()
        found = snapshot.repository.get(record_id)
        if found is None:
            raise ViewNotFound
        if found.kind != kind:
            return RedirectResponse(own_record_path(found), status_code=HTTP_308_PERMANENT_REDIRECT, headers=API_REPLY_HEADERS)
        return envelope(snapshot, services.settings, record_view(snapshot, record_id))

    return record


for record_kind, collection in RELATION_OF_KIND.items():
    api_router.add_api_route(f"/{collection}/{{record_id}}", record_route(record_kind), methods=["GET"], name=f"{record_kind}_record",
                             response_model=Envelope[RecordView], responses=WRONG_KIND_REPLY)
