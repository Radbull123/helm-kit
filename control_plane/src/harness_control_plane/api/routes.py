"""The /api routes: a collection and a record route per kind, from one table that binds each collection to its query model,
so each route has a literal path and parameters the document names; then the records of every kind, the memory read and
the settings."""

from collections.abc import Callable
from typing import Annotated, Any, Literal, Self, get_args, get_origin
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import model_validator
from starlette.responses import RedirectResponse, Response
from starlette.status import HTTP_308_PERMANENT_REDIRECT, HTTP_404_NOT_FOUND

from harness_control_plane.api.dependencies import owner_gate_of
from harness_control_plane.api.problems import PROBLEM_RESPONSES, QUERY_PROBLEM_RESPONSES, RECORD_PROBLEM_RESPONSES
from harness_control_plane.api.queries import (DESCENDING_MARK, DecisionQuery, NoQuery, QuestionQuery, RecordQuery, TaskQuery,
                                               WaitingQuery)
from harness_control_plane.api.replies import (AccessReply, CollectionReply, MemoryReply, RecordReply, SettingsReply,
                                               WaitingReply)
from harness_control_plane.api.responses import API_REPLY_HEADERS, ScrubbedJSONResponse
from harness_control_plane.memory.cache import IndexCache
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.keys import ENV_FILE_NAME
from harness_control_plane.services.listing import (DECISION_RULES, NO_RULES, QUESTION_RULES, RECORD_RULES, TASK_RULES,
                                                    SORT_FIELD, UNFILTERED_QUERY_FIELDS, ListingRules, listed)
from harness_control_plane.services.memory_port import RELATION_OF_KIND, Kind
from harness_control_plane.services.records import collection_reply, memory_reply, record_reply, records_reply, settings_reply
from harness_control_plane.services.waiting import WAITING_RULES, waiting_records, waiting_reply
from harness_control_plane.settings import WebSettings, shown_from_home

COLLECTIONS: dict[str, Kind] = {collection: kind for kind, collection in RELATION_OF_KIND.items()}

# The class itself, not FastAPI's default placeholder: with the placeholder, FastAPI serialises by a path that never calls render.
api_router = APIRouter(prefix="/api", default_response_class=ScrubbedJSONResponse, responses=PROBLEM_RESPONSES)


def cache_of(request: Request) -> IndexCache:
    return request.app.state.cache


def settings_of(request: Request) -> WebSettings:
    return request.app.state.settings


def literal_values(annotation: Any) -> tuple[Any, ...]:
    """The values a Literal allows, found inside a union such as `Literal[...] | None` too."""
    if get_origin(annotation) is Literal:
        return get_args(annotation)
    return tuple(value for member in get_args(annotation) for value in literal_values(member))


class CollectionBinding(FrozenModel):
    """What one collection route takes, and how its records are listed."""

    query_model: type[FrozenModel]
    rules: ListingRules

    @model_validator(mode="after")
    def every_field_has_a_rule(self) -> Self:
        """Checked as the app is built, so a field no rule reads, or a sort value no column orders, stops the start rather
        than failing its first request."""
        unread = set(self.query_model.model_fields) - UNFILTERED_QUERY_FIELDS - set(self.rules.filters)
        if unread:
            raise ValueError(f"{self.query_model.__name__} has fields no filter rule reads: {', '.join(sorted(unread))}")
        sort_field = self.query_model.model_fields.get(SORT_FIELD)
        sorts = literal_values(sort_field.annotation) if sort_field else ()
        unordered = [sort for sort in sorts if sort.removeprefix(DESCENDING_MARK) not in self.rules.sorts]
        if unordered:
            raise ValueError(f"{self.query_model.__name__} has sort values no column orders: {', '.join(unordered)}")
        return self


NO_QUERY = CollectionBinding(query_model=NoQuery, rules=NO_RULES)
COLLECTION_QUERIES: dict[Kind, CollectionBinding] = {
    "task": CollectionBinding(query_model=TaskQuery, rules=TASK_RULES),
    "question": CollectionBinding(query_model=QuestionQuery, rules=QUESTION_RULES),
    "decision": CollectionBinding(query_model=DecisionQuery, rules=DECISION_RULES),
    "escalation": NO_QUERY,
    "evidence": NO_QUERY,
    "action": NO_QUERY,
}
RECORDS_QUERY = CollectionBinding(query_model=RecordQuery, rules=RECORD_RULES)
WAITING_QUERY = CollectionBinding(query_model=WaitingQuery, rules=WAITING_RULES)


def collection_endpoint(kind: Kind, binding: CollectionBinding) -> Callable[..., CollectionReply]:
    query_model = binding.query_model

    def collection(request: Request, query: Annotated[query_model, Query()]) -> CollectionReply:
        return collection_reply(cache_of(request).current(), kind, query, binding.rules)

    return collection


def record_endpoint(kind: Kind) -> Callable[[Request, str], RecordReply | Response]:
    def record(request: Request, record_id: str) -> RecordReply | Response:
        index = cache_of(request).current()
        found = index.records.get(record_id)
        if found is None:
            raise HTTPException(status_code=HTTP_404_NOT_FOUND)
        if found.kind != kind:
            # Built with the API's headers itself: FastAPI sends a returned Response as it is.
            own_address = f"{api_router.prefix}/{RELATION_OF_KIND[found.kind]}/{quote(found.id, safe='')}"
            return RedirectResponse(own_address, status_code=HTTP_308_PERMANENT_REDIRECT, headers=API_REPLY_HEADERS)
        return record_reply(index, found)

    return record


for collection_name, collection_kind in COLLECTIONS.items():
    api_router.add_api_route(f"/{collection_name}", collection_endpoint(collection_kind, COLLECTION_QUERIES[collection_kind]),
                             methods=["GET"], name=f"{collection_kind}_collection", response_model=CollectionReply,
                             responses=QUERY_PROBLEM_RESPONSES)
    api_router.add_api_route(f"/{collection_name}/{{record_id}}", record_endpoint(collection_kind), methods=["GET"],
                             name=f"{collection_kind}_record", response_model=RecordReply,
                             responses=RECORD_PROBLEM_RESPONSES)


@api_router.get("/records", response_model=CollectionReply, responses=QUERY_PROBLEM_RESPONSES)
def records(request: Request, query: Annotated[RECORDS_QUERY.query_model, Query()]) -> CollectionReply:
    """Every kind in one collection, for search: a list across kinds has no record address of its own."""
    return records_reply(cache_of(request).current(), query, RECORDS_QUERY.rules)


@api_router.get("/waiting", response_model=WaitingReply, responses=QUERY_PROBLEM_RESPONSES)
def waiting(request: Request, query: Annotated[WAITING_QUERY.query_model, Query()]) -> WaitingReply:
    """What waits for the owner and why, as the owner's rule decides it here; how each reason reads is the screen's."""
    index = cache_of(request).current()
    return waiting_reply(index, listed(waiting_records(index), query, WAITING_QUERY.rules))


@api_router.get("/memory")
def memory(request: Request) -> MemoryReply:
    cache = cache_of(request)
    index = cache.current()  # first, so a read due now is the one named
    return memory_reply(settings_of(request).memory_root.name, index, cache.loaded_at, cache.failure)


@api_router.get("/settings")
def settings(request: Request) -> SettingsReply:
    return settings_reply(settings_of(request))


@api_router.get("/access")
def access(request: Request) -> AccessReply:
    """Answers on every local host, so a screen anywhere can say where the owner unlocks; it reads no cookie and carries no token."""
    if owner_gate_of(request) is not None:
        return AccessReply(writes="on", env_file=None)
    return AccessReply(writes="off", env_file=shown_from_home(settings_of(request).workspace_root / ENV_FILE_NAME))
