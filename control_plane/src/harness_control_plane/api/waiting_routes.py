"""/api/waiting: what waits for the owner and why, as the owner's rule decides it on the server, and whether an owner reply would bind to one record."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from starlette.status import HTTP_503_SERVICE_UNAVAILABLE

from harness_control_plane.api.base import CollectionBinding, reads_router
from harness_control_plane.api.dependencies import Providers
from harness_control_plane.api.problems import QUERY_PROBLEM_RESPONSES, problem_responses
from harness_control_plane.api.queries import WaitingQuery
from harness_control_plane.api.replies import OwnerDecidesReply, WaitingReply
from harness_control_plane.services.waiting import WAITING_RULES, WaitingService

WAITING_QUERY = CollectionBinding(query_model=WaitingQuery, rules=WAITING_RULES)
# 422 alone: the route takes no query, but its path id never misses (an id memory does not hold is a plain no), so unlike a
# record route it has no 404.
DECIDES_RESPONSES = QUERY_PROBLEM_RESPONSES
WAITING_RESPONSES = QUERY_PROBLEM_RESPONSES | problem_responses((HTTP_503_SERVICE_UNAVAILABLE,))


def waiting_router(providers: Providers) -> APIRouter:
    router = reads_router()
    WaitingDep = Annotated[WaitingService, Depends(providers.waiting)]

    @router.get("/waiting", response_model=WaitingReply, responses=WAITING_RESPONSES)
    async def waiting(query: Annotated[WAITING_QUERY.query_model, Query()], waiting_service: WaitingDep) -> WaitingReply:
        """What waits for the owner and why, as the owner's rule decides it here; how each reason reads is the screen's."""
        return await waiting_service.waiting(query, WAITING_QUERY.rules)

    @router.get("/waiting/decides/{record_id}", response_model=OwnerDecidesReply, responses=DECIDES_RESPONSES)
    async def owner_decides(record_id: str, waiting_service: WaitingDep) -> OwnerDecidesReply:
        """Whether an owner reply would bind to this record, listed in Waiting for you or not; an id memory does not hold is a plain no."""
        return OwnerDecidesReply(decides=await waiting_service.decides(record_id))

    return router
