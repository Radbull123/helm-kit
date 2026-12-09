"""/api/waiting: what waits for the owner and why, as the owner's rule decides it on the server."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from harness_control_plane.api.dependencies import Providers
from harness_control_plane.api.problems import QUERY_PROBLEM_RESPONSES
from harness_control_plane.api.queries import WaitingQuery
from harness_control_plane.api.replies import WaitingReply
from harness_control_plane.api.routes import CollectionBinding, reads_router
from harness_control_plane.services.waiting import WAITING_RULES, WaitingService

WAITING_QUERY = CollectionBinding(query_model=WaitingQuery, rules=WAITING_RULES)


def waiting_router(providers: Providers) -> APIRouter:
    router = reads_router()
    WaitingDep = Annotated[WaitingService, Depends(providers.waiting)]

    @router.get("/waiting", response_model=WaitingReply, responses=QUERY_PROBLEM_RESPONSES)
    async def waiting(query: Annotated[WAITING_QUERY.query_model, Query()], waiting_service: WaitingDep) -> WaitingReply:
        """What waits for the owner and why, as the owner's rule decides it here; how each reason reads is the screen's."""
        return await waiting_service.waiting(query, WAITING_QUERY.rules)

    return router
