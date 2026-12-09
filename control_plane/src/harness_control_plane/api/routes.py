"""The /api record routes: a collection and a record route per kind, from one table that binds each collection to its query
model, so each route has a literal path and parameters the document names; then the records of every kind, for search."""

from collections.abc import Callable, Coroutine
from typing import Annotated, Any, Literal, Self, get_args, get_origin
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import model_validator
from starlette.responses import RedirectResponse, Response
from starlette.status import HTTP_308_PERMANENT_REDIRECT, HTTP_404_NOT_FOUND

from harness_control_plane.api.dependencies import Providers
from harness_control_plane.api.problems import PROBLEM_RESPONSES, QUERY_PROBLEM_RESPONSES, RECORD_PROBLEM_RESPONSES
from harness_control_plane.api.queries import DESCENDING_MARK, DecisionQuery, NoQuery, QuestionQuery, RecordQuery, TaskQuery
from harness_control_plane.api.replies import CollectionReply, RecordReply
from harness_control_plane.api.responses import API_REPLY_HEADERS, ScrubbedJSONResponse
from harness_control_plane.models import FrozenModel
from harness_control_plane.services.listing import (DECISION_RULES, NO_RULES, QUESTION_RULES, RECORD_RULES, TASK_RULES,
                                                    SORT_FIELD, UNFILTERED_QUERY_FIELDS, ListingRules)
from harness_control_plane.services.memory_port import RELATION_OF_KIND, Kind
from harness_control_plane.services.records import RecordElsewhere, RecordService

API_PREFIX = "/api"
COLLECTIONS: dict[str, Kind] = {collection: kind for kind, collection in RELATION_OF_KIND.items()}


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


def reads_router() -> APIRouter:
    """A router for reads under /api. The reply class itself, not FastAPI's default placeholder: with the placeholder, FastAPI
    serialises by a path that never calls render."""
    return APIRouter(prefix=API_PREFIX, default_response_class=ScrubbedJSONResponse, responses=PROBLEM_RESPONSES)


def record_routers(providers: Providers) -> list[APIRouter]:
    """One router per kind, its collection and its record route, then the search across kinds."""
    RecordsDep = Annotated[RecordService, Depends(providers.records)]

    def collection_endpoint(kind: Kind, binding: CollectionBinding) -> Callable[..., Coroutine[Any, Any, CollectionReply]]:
        query_model = binding.query_model

        async def collection(query: Annotated[query_model, Query()], records: RecordsDep) -> CollectionReply:
            return await records.collection(kind, query, binding.rules)

        return collection

    def record_endpoint(kind: Kind) -> Callable[..., Coroutine[Any, Any, RecordReply | Response]]:
        async def record(record_id: str, records: RecordsDep) -> RecordReply | Response:
            match await records.record(kind, record_id):
                case None:
                    raise HTTPException(status_code=HTTP_404_NOT_FOUND)
                case RecordElsewhere(kind=own_kind, id=own_id):
                    # Built with the API's headers itself: FastAPI sends a returned Response as it is.
                    own_address = f"{API_PREFIX}/{RELATION_OF_KIND[own_kind]}/{quote(own_id, safe='')}"
                    return RedirectResponse(own_address, status_code=HTTP_308_PERMANENT_REDIRECT, headers=API_REPLY_HEADERS)
                case found:
                    return found

        return record

    routers: list[APIRouter] = []
    for collection_name, collection_kind in COLLECTIONS.items():
        router = reads_router()
        router.add_api_route(f"/{collection_name}", collection_endpoint(collection_kind, COLLECTION_QUERIES[collection_kind]),
                             methods=["GET"], name=f"{collection_kind}_collection", response_model=CollectionReply,
                             responses=QUERY_PROBLEM_RESPONSES)
        router.add_api_route(f"/{collection_name}/{{record_id}}", record_endpoint(collection_kind), methods=["GET"],
                             name=f"{collection_kind}_record", response_model=RecordReply,
                             responses=RECORD_PROBLEM_RESPONSES)
        routers.append(router)

    search = reads_router()

    @search.get("/records", response_model=CollectionReply, responses=QUERY_PROBLEM_RESPONSES)
    async def records(query: Annotated[RECORDS_QUERY.query_model, Query()], record_service: RecordsDep) -> CollectionReply:
        """Every kind in one collection, for search: a list across kinds has no record address of its own."""
        return await record_service.search(query, RECORDS_QUERY.rules)

    return [*routers, search]
