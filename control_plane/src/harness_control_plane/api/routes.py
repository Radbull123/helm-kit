"""The /api record routes: a collection and a record route per kind, from one table that binds each collection to its query
model, so each route has a literal path and parameters the document names; then the records of every kind, for search."""

from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from starlette.responses import RedirectResponse, Response
from starlette.status import HTTP_308_PERMANENT_REDIRECT, HTTP_404_NOT_FOUND

from harness_control_plane.api.base import API_PREFIX, CollectionBinding, reads_router
from harness_control_plane.api.dependencies import Providers
from harness_control_plane.api.problems import QUERY_PROBLEM_RESPONSES, RECORD_PROBLEM_RESPONSES
from harness_control_plane.api.queries import DecisionQuery, NoQuery, QuestionQuery, RecordQuery, TaskQuery
from harness_control_plane.api.replies import CollectionReply, RecordReply
from harness_control_plane.api.responses import API_REPLY_HEADERS
from harness_control_plane.services.listing import DECISION_RULES, NO_RULES, QUESTION_RULES, RECORD_RULES, TASK_RULES
from harness_control_plane.services.memory_port import RELATION_OF_KIND, Kind
from harness_control_plane.services.records import RecordElsewhere, RecordService

COLLECTIONS: dict[str, Kind] = {collection: kind for kind, collection in RELATION_OF_KIND.items()}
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


def kind_router(collection_name: str, kind: Kind, records_dependency: Any) -> APIRouter:
    """One kind's collection and record routes; `records_dependency` is the RecordService parameter the providers bind."""
    binding = COLLECTION_QUERIES[kind]

    async def collection(query: Annotated[binding.query_model, Query()], records: records_dependency) -> CollectionReply:
        return await records.collection(kind, query, binding.rules)

    async def record(record_id: str, records: records_dependency) -> RecordReply | Response:
        match await records.record(kind, record_id):
            case None:
                raise HTTPException(status_code=HTTP_404_NOT_FOUND)
            case RecordElsewhere(kind=own_kind, id=own_id):
                # Built with the API's headers itself: FastAPI sends a returned Response as it is.
                own_address = f"{API_PREFIX}/{RELATION_OF_KIND[own_kind]}/{quote(own_id, safe='')}"
                return RedirectResponse(own_address, status_code=HTTP_308_PERMANENT_REDIRECT, headers=API_REPLY_HEADERS)
            case found:
                return found

    router = reads_router()
    router.add_api_route(f"/{collection_name}", collection, methods=["GET"], name=f"{kind}_collection",
                         response_model=CollectionReply, responses=QUERY_PROBLEM_RESPONSES)
    router.add_api_route(f"/{collection_name}/{{record_id}}", record, methods=["GET"], name=f"{kind}_record",
                         response_model=RecordReply, responses=RECORD_PROBLEM_RESPONSES)
    return router


def record_routers(providers: Providers) -> list[APIRouter]:
    """One router per kind, then the search across kinds."""
    RecordsDep = Annotated[RecordService, Depends(providers.records)]
    search = reads_router()

    @search.get("/records", response_model=CollectionReply, responses=QUERY_PROBLEM_RESPONSES)
    async def records(query: Annotated[RECORDS_QUERY.query_model, Query()], record_service: RecordsDep) -> CollectionReply:
        """Every kind in one collection, for search: a list across kinds has no record address of its own."""
        return await record_service.search(query, RECORDS_QUERY.rules)

    return [*(kind_router(collection_name, kind, RecordsDep) for collection_name, kind in COLLECTIONS.items()), search]
