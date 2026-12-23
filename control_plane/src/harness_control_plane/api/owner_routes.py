"""The owner's routes under /api/owner, on the one OwnerGate: every check runs at the endpoint, on every call, in the
fixed order, and no route declares a body, so FastAPI reads none before the session is checked. Only `harness owner` writes.
/api/access sits beside them: whether owner writes are on, for every screen."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from starlette.status import HTTP_404_NOT_FOUND

from harness_control_plane.api.base import API_PREFIX
from harness_control_plane.api.dependencies import GateDependencies, Providers
from harness_control_plane.api.owner_forms_doc import CHANGE_FORM, LOCK_FORM, PREVIEW_FORM, UNLOCK_FORM, WRITE_FORM, form_body
from harness_control_plane.api.owner_gate import UNLOCK_REFUSALS, OwnerGate, OwnerRequest
from harness_control_plane.api.owner_replies import OwnerSessionReply, PreviewReply, ReplyTargetReply
from harness_control_plane.api.problems import PROBLEM_RESPONSES, RECORD_PROBLEM_RESPONSES, problem_response, problem_responses
from harness_control_plane.api.replies import AccessReply
from harness_control_plane.api.responses import REC_TAG_FIELD, OwnerJSONResponse, ScrubbedJSONResponse
from harness_control_plane.owner.forms import CONFIRM_FIELD, CSRF_FIELD, change_form, owner_form, unlock_code
from harness_control_plane.owner.keys import ENV_FILE_NAME
from harness_control_plane.owner.refusal import (
    HTTP_BAD_REQUEST,
    HTTP_CONFLICT,
    HTTP_LENGTH_REQUIRED,
    HTTP_TOO_LARGE,
    HTTP_TOO_MANY,
    HTTP_UNSUPPORTED_TYPE,
    OwnerRefused,
    RefusalReason,
)
from harness_control_plane.owner.sessions import LOGIN_MAX_SECONDS, OwnerSession
from harness_control_plane.services.chat import ENDED_BY_LOCK, ChatService
from harness_control_plane.services.owner_actions import OwnerActions
from harness_control_plane.services.owner_port import CliResult
from harness_control_plane.services.waiting import WaitingService
from harness_control_plane.settings import WebSettings, shown_from_home

OWNER = "/owner"
# What any owner POST can be refused for besides every route's 403 and 405: its form, its length, its size, its type, its rate.
POST_REFUSALS = (HTTP_BAD_REQUEST, HTTP_LENGTH_REQUIRED, HTTP_TOO_LARGE, HTTP_UNSUPPORTED_TYPE, HTTP_TOO_MANY)
LOCK_RESPONSES = problem_responses(POST_REFUSALS)
UNLOCK_RESPONSES = problem_responses((*POST_REFUSALS, HTTP_404_NOT_FOUND, HTTP_CONFLICT))
SESSION_RESPONSES = problem_responses((HTTP_404_NOT_FOUND,))
ACTION_RESPONSES = problem_responses((*POST_REFUSALS, HTTP_CONFLICT))
CSRF_ONLY = frozenset({CSRF_FIELD})
CONFIRM_ONLY = frozenset({CONFIRM_FIELD})
REC_TAG_ONLY = frozenset({REC_TAG_FIELD})
CLI_REFUSED: RefusalReason = "cli"
LOCKED = OwnerSessionReply(state="locked", csrf=None, ends_at=None)


def owner_reply(reply: BaseModel, protocol_fields: frozenset[str] = frozenset()) -> OwnerJSONResponse:
    """Built here rather than by FastAPI, so each route names the protocol values its reply carries and can set its cookie."""
    return OwnerJSONResponse(reply.model_dump(mode="json"), protocol_fields=protocol_fields)


def session_reply(owner_gate: OwnerGate, session: OwnerSession | None) -> OwnerSessionReply:
    """Locked, or this login's CSRF token and the moment it ends at the latest."""
    if session is None:
        return LOCKED
    ends_at = datetime.fromtimestamp(session.created + LOGIN_MAX_SECONDS, UTC)
    return OwnerSessionReply(state="unlocked", csrf=owner_gate.csrf_for(session), ends_at=ends_at)


def cli_refusal(result: CliResult) -> Response:
    """A refusal of `harness owner`: its own reason, as it wrote it, is the detail, and its kind tells the screen what to add to it, or to say in its place."""
    return problem_response(HTTP_CONFLICT, reason=CLI_REFUSED, detail=result.reason, refusal=result.refusal)


def change_refusal(result: CliResult) -> Response:
    """A refused change also names, for a status change, the feature's status as the CLI read it, so the page never parses the reason."""
    return problem_response(HTTP_CONFLICT, reason=CLI_REFUSED, detail=result.reason, refusal=result.refusal, current_status=result.current_status)


def owner_access_router(providers: Providers, gates: GateDependencies) -> APIRouter:
    OwnerRequestDep = Annotated[OwnerRequest, Depends(gates.write_gate)]
    UnlockFieldsDep = Annotated[dict[str, str], Depends(gates.unlock_gate)]
    OwnerGateDep = Annotated[OwnerGate, Depends(gates.require_owner_gate)]
    OwnerReadDep = Annotated[OwnerGate, Depends(gates.owner_read_gate)]
    OwnerActionsDep = Annotated[OwnerActions, Depends(gates.owner_actions)]
    ChatDep = Annotated[ChatService, Depends(gates.chat_service)]
    WaitingDep = Annotated[WaitingService, Depends(providers.waiting)]
    LaunchGate = Annotated[OwnerGate | None, Depends(providers.owner_gate)]
    SettingsDep = Annotated[WebSettings, Depends(providers.settings)]
    router = APIRouter(prefix=API_PREFIX, default_response_class=OwnerJSONResponse, responses=PROBLEM_RESPONSES)

    @router.get("/access", response_class=ScrubbedJSONResponse)
    async def access(owner_gate: LaunchGate, web_settings: SettingsDep) -> AccessReply:
        """Answers on every local host, so a screen anywhere can say where the owner unlocks; it reads no cookie and carries no token."""
        if owner_gate is not None:
            return AccessReply(writes="on", env_file=None)
        return AccessReply(writes="off", env_file=shown_from_home(web_settings.workspace_root / ENV_FILE_NAME))

    @router.get(f"{OWNER}/session", response_model=OwnerSessionReply, responses=SESSION_RESPONSES)
    async def read_owner_session(request: Request, owner_gate: OwnerReadDep) -> Response:
        """This browser's login, for a same-origin fetch on the owner host."""
        return owner_reply(session_reply(owner_gate, owner_gate.session_of(request)), CSRF_ONLY)

    @router.post(f"{OWNER}/unlock", response_model=OwnerSessionReply, responses=UNLOCK_RESPONSES, openapi_extra=form_body(UNLOCK_FORM))
    async def start_login(request: Request, fields: UnlockFieldsDep, owner_gate: OwnerGateDep) -> Response:
        """The first valid code wins: the reply is the new login, its cookie set; a refused code names why, and no CSRF is asked of it."""
        outcome = await owner_gate.log_in(request, await owner_gate.parsed(request, unlock_code, fields))
        if outcome.session is None:
            raise OwnerRefused(UNLOCK_REFUSALS[outcome.result])  # log_in has written its line
        reply = owner_reply(session_reply(owner_gate, outcome.session), CSRF_ONLY)
        owner_gate.set_login_cookie(reply, outcome.session)
        return reply

    @router.post(f"{OWNER}/lock", response_model=OwnerSessionReply, responses=LOCK_RESPONSES, openapi_extra=form_body(LOCK_FORM))
    async def end_login(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep, chat: ChatDep) -> Response:
        """Ends this login, and the chat it opened, and clears its cookie."""
        chat.close(ENDED_BY_LOCK)
        await owner_gate.log_out(request, owner.session)
        reply = owner_reply(LOCKED, CSRF_ONLY)
        owner_gate.clear_login_cookie(reply)
        return reply

    @router.post(f"{OWNER}/previews", response_model=PreviewReply, responses=ACTION_RESPONSES, openapi_extra=form_body(PREVIEW_FORM))
    async def make_preview(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep, actions: OwnerActionsDep) -> Response:
        """A dry run of the owner's action, and a confirm token bound to this login, this action and this preview."""
        form = await owner_gate.parsed(request, owner_form, owner.fields)
        outcome = await actions.preview(request.url.path, owner.session, form)
        if outcome.confirm is None:
            return cli_refusal(outcome.result)
        return owner_reply(PreviewReply(result=outcome.result, confirm=outcome.confirm), CONFIRM_ONLY)

    @router.post(f"{OWNER}/writes", response_model=CliResult, responses=ACTION_RESPONSES, openapi_extra=form_body(WRITE_FORM))
    async def make_write(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep, actions: OwnerActionsDep) -> Response:
        """The confirm token is spent before the CLI runs, so a double click writes once; memory is read again after every write the
        gate admitted, before either answer, so the next read shows what the CLI saw."""
        form = await owner_gate.parsed(request, owner_form, owner.fields)
        result = await actions.write(request.url.path, owner.session, form)
        return cli_refusal(result) if result.status == "refused" else owner_reply(result)

    @router.post(f"{OWNER}/changes", response_model=CliResult, responses=ACTION_RESPONSES, openapi_extra=form_body(CHANGE_FORM))
    async def make_change(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep, actions: OwnerActionsDep) -> Response:
        """Written at once, with no preview or confirm: the gate's checks, then the form, then harness owner once."""
        form = await owner_gate.parsed(request, change_form, owner.fields)
        result = await actions.change(request.url.path, form)
        return change_refusal(result) if result.status == "refused" else owner_reply(result)

    @router.get(f"{OWNER}/targets/{{record_id}}", response_model=ReplyTargetReply, responses=RECORD_PROBLEM_RESPONSES,
                dependencies=[Depends(gates.owner_target_gate)])
    async def read_target(record_id: str, waiting: WaitingDep) -> Response:
        """What an owner reply to this record binds to; a record nothing binds to is not found and leaves no log line."""
        target = await waiting.reply_target(record_id)
        if target is None:
            raise HTTPException(status_code=HTTP_404_NOT_FOUND)
        return owner_reply(target, REC_TAG_ONLY)

    return router
