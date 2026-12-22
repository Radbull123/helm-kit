"""/api/digests: the digest days, and one day as harness works it out. Both only read."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from starlette.status import HTTP_200_OK, HTTP_404_NOT_FOUND, HTTP_503_SERVICE_UNAVAILABLE

from harness_control_plane.api.base import reads_router
from harness_control_plane.api.dependencies import Providers
from harness_control_plane.api.problems import DAY_VIEW_REF, RECORD_PROBLEM_RESPONSES, problem_responses
from harness_control_plane.api.replies import DigestsReply
from harness_control_plane.services.digest_port import DigestReader

UNREADABLE_RESPONSES = problem_responses((HTTP_503_SERVICE_UNAVAILABLE,))


def digest_router(providers: Providers) -> APIRouter:
    router = reads_router()
    DigestDep = Annotated[DigestReader, Depends(providers.digests)]

    @router.get("/digests", responses=UNREADABLE_RESPONSES)
    async def digests(reader: DigestDep) -> DigestsReply:
        """Every digest day, newest first, each with how many of its decisions still wait."""
        return DigestsReply(items=await reader.days())

    @router.get("/digests/{day}", response_model=None,
                responses={HTTP_200_OK: {"content": {"application/json": {"schema": {"$ref": DAY_VIEW_REF}}}},
                           **RECORD_PROBLEM_RESPONSES, **UNREADABLE_RESPONSES})
    async def digest_day(day: str, reader: DigestDep) -> dict[str, Any]:
        """One day as harness digest show --json prints it, scrubbed."""
        view = await reader.day(day)
        if view is None:
            raise HTTPException(status_code=HTTP_404_NOT_FOUND)
        return view

    return router
