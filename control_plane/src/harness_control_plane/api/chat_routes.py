"""The owner's chat under /api/owner/chat, on the one OwnerGate: the read answers a live login on the owner host. No route declares a
body, so FastAPI reads none before the gate has run, and only `harness owner converse` writes."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.status import (HTTP_404_NOT_FOUND, HTTP_409_CONFLICT, HTTP_422_UNPROCESSABLE_CONTENT, HTTP_502_BAD_GATEWAY,
                              HTTP_503_SERVICE_UNAVAILABLE)

from harness_control_plane.api.base import API_PREFIX
from harness_control_plane.api.dependencies import GateDependencies
from harness_control_plane.api.owner_forms_doc import CHAT_FORM, LOCK_FORM, form_body
from harness_control_plane.api.owner_gate import OwnerGate, OwnerRequest
from harness_control_plane.api.owner_replies import ChatReadReply, ChatTurnReply
from harness_control_plane.api.owner_routes import POST_REFUSALS, owner_reply
from harness_control_plane.api.problems import PROBLEM_RESPONSES, RECORD_PROBLEM_RESPONSES, problem_response, problem_responses
from harness_control_plane.api.responses import OwnerJSONResponse, ScrubbedJSONResponse
from harness_control_plane.owner.forms import chat_form
from harness_control_plane.owner.sessions import OwnerSession
from harness_control_plane.services.chat import ChatService, TurnMayBeWritten, TurnNotKept

CHAT = "/owner/chat"
FINISH_RESPONSES = problem_responses((*POST_REFUSALS, HTTP_404_NOT_FOUND, HTTP_422_UNPROCESSABLE_CONTENT))
START_RESPONSES = FINISH_RESPONSES | problem_responses((HTTP_503_SERVICE_UNAVAILABLE,))
TURN_RESPONSES = problem_responses((*POST_REFUSALS, HTTP_404_NOT_FOUND, HTTP_409_CONFLICT, HTTP_422_UNPROCESSABLE_CONTENT,
                                    HTTP_502_BAD_GATEWAY, HTTP_503_SERVICE_UNAVAILABLE))


def chat_router(gates: GateDependencies) -> APIRouter:
    ChatDep = Annotated[ChatService, Depends(gates.chat_service)]
    TurnRequestDep = Annotated[OwnerRequest, Depends(gates.chat_write_gate)]
    OwnerRequestDep = Annotated[OwnerRequest, Depends(gates.write_gate)]
    LoginDep = Annotated[OwnerSession, Depends(gates.owner_target_gate)]
    OwnerGateDep = Annotated[OwnerGate, Depends(gates.require_owner_gate)]
    router = APIRouter(prefix=API_PREFIX, default_response_class=OwnerJSONResponse, responses=PROBLEM_RESPONSES)

    def chat_reply(reply: ChatReadReply | None) -> Response:
        if reply is None:
            raise HTTPException(status_code=HTTP_404_NOT_FOUND)
        return ScrubbedJSONResponse(reply.model_dump(mode="json"))

    @router.get(f"{CHAT}/{{record_id}}", response_model=ChatReadReply, response_class=ScrubbedJSONResponse, responses=RECORD_PROBLEM_RESPONSES)
    async def read_conversation(record_id: str, login: LoginDep, chat: ChatDep) -> Response:
        """The open chat, else the record's newest conversation as memory's HEAD holds it."""
        return chat_reply(await chat.shown(record_id, login))

    @router.get(CHAT, response_model=ChatReadReply, response_class=ScrubbedJSONResponse, responses=problem_responses((HTTP_404_NOT_FOUND,)))
    async def read_open_chat(login: LoginDep, chat: ChatDep) -> Response:
        """The open chat, for a page with no record open."""
        return chat_reply(await chat.shown(None, login))

    @router.post(f"{CHAT}/{{record_id}}/start", response_model=ChatReadReply, response_class=ScrubbedJSONResponse, responses=START_RESPONSES,
                 openapi_extra=form_body(LOCK_FORM))
    async def start_chat(request: Request, record_id: str, owner: OwnerRequestDep, chat: ChatDep) -> Response:
        """Opens the chat on the record; no session starts, and a chat already open stays as it is."""
        return chat_reply(await chat.start(request.url.path, record_id, owner.session))

    @router.post(f"{CHAT}/{{record_id}}/finish", response_model=ChatReadReply, response_class=ScrubbedJSONResponse, responses=FINISH_RESPONSES,
                 openapi_extra=form_body(LOCK_FORM))
    async def finish_chat(request: Request, record_id: str, owner: OwnerRequestDep, chat: ChatDep) -> Response:
        """Ends the record's chat and its running turn at once; answers when memory holds that turn."""
        return chat_reply(await chat.finish(request.url.path, record_id, owner.session))

    @router.post(f"{CHAT}/{{record_id}}/turns", response_model=ChatTurnReply, responses=TURN_RESPONSES, openapi_extra=form_body(CHAT_FORM))
    async def send_turn(request: Request, record_id: str, owner: TurnRequestDep, owner_gate: OwnerGateDep, chat: ChatDep) -> Response:
        """One turn, handed to the chat's session, then written into the record's newest conversation in memory; a refusal writes nothing."""
        form = await owner_gate.parsed(request, chat_form, owner.fields)
        reply = await chat.turn(request.url.path, record_id, form, owner.session)
        if reply is None:
            raise HTTPException(status_code=HTTP_404_NOT_FOUND)
        if isinstance(reply, TurnNotKept):
            return problem_response(HTTP_502_BAD_GATEWAY, reason="not written", detail=reply.sentence, reply=reply.reply)
        if isinstance(reply, TurnMayBeWritten):
            return problem_response(HTTP_502_BAD_GATEWAY, detail=reply.sentence)  # no reason: the front end reads a bare 502 as an unknown outcome
        return owner_reply(reply)

    return router
