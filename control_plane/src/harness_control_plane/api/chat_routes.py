"""The owner's chat under /api/owner/chat, on the one OwnerGate: the read answers a live login on the owner host. No route declares a
body, so FastAPI reads none before the gate has run, and only `harness owner converse` writes."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.status import (HTTP_404_NOT_FOUND, HTTP_409_CONFLICT, HTTP_422_UNPROCESSABLE_CONTENT, HTTP_502_BAD_GATEWAY,
                              HTTP_503_SERVICE_UNAVAILABLE)

from harness_control_plane.api.base import API_PREFIX
from harness_control_plane.api.dependencies import GateDependencies
from harness_control_plane.api.owner_forms_doc import CHAT_FORM, form_body
from harness_control_plane.api.owner_gate import OwnerGate, OwnerRequest
from harness_control_plane.api.owner_replies import ChatReadReply, ChatTurnReply
from harness_control_plane.api.owner_routes import POST_REFUSALS, owner_reply
from harness_control_plane.api.problems import PROBLEM_RESPONSES, RECORD_PROBLEM_RESPONSES, problem_response, problem_responses
from harness_control_plane.api.responses import OwnerJSONResponse, ScrubbedJSONResponse
from harness_control_plane.owner.forms import chat_form
from harness_control_plane.services.chat import ChatService, TurnMayBeWritten, TurnNotKept

CHAT = "/owner/chat"
TURN_RESPONSES = problem_responses((*POST_REFUSALS, HTTP_404_NOT_FOUND, HTTP_409_CONFLICT, HTTP_422_UNPROCESSABLE_CONTENT,
                                    HTTP_502_BAD_GATEWAY, HTTP_503_SERVICE_UNAVAILABLE))


def chat_router(gates: GateDependencies) -> APIRouter:
    ChatDep = Annotated[ChatService, Depends(gates.chat_service)]
    TurnRequestDep = Annotated[OwnerRequest, Depends(gates.chat_write_gate)]
    OwnerGateDep = Annotated[OwnerGate, Depends(gates.require_owner_gate)]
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

    @router.post(f"{CHAT}/{{record_id}}/turns", response_model=ChatTurnReply, responses=TURN_RESPONSES, openapi_extra=form_body(CHAT_FORM))
    async def send_turn(request: Request, record_id: str, owner: TurnRequestDep, owner_gate: OwnerGateDep, chat: ChatDep) -> Response:
        """One turn, handed to the chat's session, then written into the record's newest conversation in memory; a refusal writes nothing."""
        form = await owner_gate.parsed(request, chat_form, owner.fields)
        reply = await chat.turn(request.url.path, record_id, form)
        if reply is None:
            raise HTTPException(status_code=HTTP_404_NOT_FOUND)
        if isinstance(reply, TurnNotKept):
            return problem_response(HTTP_502_BAD_GATEWAY, reason="not written", detail=reply.sentence, reply=reply.reply)
        if isinstance(reply, TurnMayBeWritten):
            return problem_response(HTTP_502_BAD_GATEWAY, detail=reply.sentence)  # no reason: the front end reads a bare 502 as an unknown outcome
        return owner_reply(reply)

    return router
