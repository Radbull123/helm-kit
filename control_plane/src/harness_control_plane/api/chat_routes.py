"""The owner's chat under /api/owner/chat, on the one OwnerGate: the read answers a live login on the owner host. No route declares a
body, so FastAPI reads none before the gate has run, and only `harness owner converse` writes."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from starlette.status import HTTP_404_NOT_FOUND

from harness_control_plane.api.base import API_PREFIX
from harness_control_plane.api.dependencies import GateDependencies
from harness_control_plane.api.owner_replies import ChatReadReply
from harness_control_plane.api.problems import PROBLEM_RESPONSES, RECORD_PROBLEM_RESPONSES, problem_responses
from harness_control_plane.api.responses import OwnerJSONResponse, ScrubbedJSONResponse
from harness_control_plane.services.chat import ChatService

CHAT = "/owner/chat"


def chat_router(gates: GateDependencies) -> APIRouter:
    ChatDep = Annotated[ChatService, Depends(gates.chat_service)]
    router = APIRouter(prefix=API_PREFIX, default_response_class=OwnerJSONResponse, responses=PROBLEM_RESPONSES)

    @router.get(f"{CHAT}/{{record_id}}", response_model=ChatReadReply, response_class=ScrubbedJSONResponse,
                responses=RECORD_PROBLEM_RESPONSES, dependencies=[Depends(gates.owner_target_gate)])
    async def read_conversation(record_id: str, chat: ChatDep) -> Response:
        """The record's newest conversation as memory's HEAD holds it, or, while the chat is off, how to turn it on."""
        reply = await chat.conversation(record_id)
        if reply is None:
            raise HTTPException(status_code=HTTP_404_NOT_FOUND)
        return ScrubbedJSONResponse(reply.model_dump(mode="json"))

    @router.get(CHAT, response_model=ChatReadReply, response_class=ScrubbedJSONResponse,
                responses=problem_responses((HTTP_404_NOT_FOUND,)), dependencies=[Depends(gates.owner_target_gate)])
    async def read_switch(chat: ChatDep) -> Response:
        """With no record bound: whether the chat is on, and while it is off, how to turn it on."""
        return ScrubbedJSONResponse((await chat.switch()).model_dump(mode="json"))

    return router
