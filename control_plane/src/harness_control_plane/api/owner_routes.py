"""The owner's routes under /api/owner, on the one OwnerGate: every check runs at the endpoint, on every call, in the
fixed order, and no route declares a body, so FastAPI reads none before the session is checked. Only `harness owner` writes."""

from datetime import UTC, datetime
from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from starlette.status import HTTP_404_NOT_FOUND

from harness_control_plane.api.dependencies import GateDependencies, Providers
from harness_control_plane.api.owner_forms_doc import LOCK_FORM, PREVIEW_FORM, UNLOCK_FORM, WRITE_FORM, form_body
from harness_control_plane.api.owner_gate import CONFIRM_REFUSED, CONFIRM_SPENT, UNLOCK_REFUSALS, OwnerGate, OwnerRequest
from harness_control_plane.api.owner_replies import OwnerSessionReply, PreviewReply, ReplyTargetReply
from harness_control_plane.api.problems import PROBLEM_RESPONSES, RECORD_PROBLEM_RESPONSES, problem_response, problem_responses
from harness_control_plane.api.responses import REC_TAG_FIELD, OwnerJSONResponse
from harness_control_plane.memory.cache import IndexCache
from harness_control_plane.owner.forms import CONFIRM_FIELD, CSRF_FIELD, owner_form, unlock_code
from harness_control_plane.owner.refusal import (
    HTTP_BAD_REQUEST,
    HTTP_CONFLICT,
    HTTP_LENGTH_REQUIRED,
    HTTP_TOO_LARGE,
    HTTP_TOO_MANY,
    HTTP_UNSUPPORTED_TYPE,
    REFUSED_PREFIX,
    OwnerRefused,
    RefusalReason,
)
from harness_control_plane.owner.route_steps import parsed, record_result
from harness_control_plane.owner.sessions import LOGIN_MAX_SECONDS, OwnerSession
from harness_control_plane.services.owner_port import CliResult, OwnerRunner
from harness_control_plane.services.waiting import owner_target

OWNER_API_PREFIX = "/api/owner"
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
    """A refusal of `harness owner`: its own reason, as it wrote it, is the detail; the screen adds that nothing was written."""
    return problem_response(HTTP_CONFLICT, reason=CLI_REFUSED, detail=result.reason)


def owner_api_router(providers: Providers, gates: GateDependencies) -> APIRouter:
    OwnerRequestDep = Annotated[OwnerRequest, Depends(gates.write_gate)]
    UnlockFieldsDep = Annotated[dict[str, str], Depends(gates.unlock_gate)]
    OwnerGateDep = Annotated[OwnerGate, Depends(gates.require_owner_gate)]
    OwnerReadDep = Annotated[OwnerGate, Depends(gates.owner_read_gate)]
    RunnerDep = Annotated[OwnerRunner, Depends(providers.runner)]
    ReaderDep = Annotated[IndexCache, Depends(providers.reader)]
    router = APIRouter(prefix=OWNER_API_PREFIX, default_response_class=OwnerJSONResponse, responses=PROBLEM_RESPONSES)

    @router.get("/session", response_model=OwnerSessionReply, responses=SESSION_RESPONSES)
    def read_owner_session(request: Request, owner_gate: OwnerReadDep) -> Response:
        """This browser's login, for a same-origin fetch on the owner host."""
        return owner_reply(session_reply(owner_gate, owner_gate.session_of(request)), CSRF_ONLY)

    @router.post("/unlock", response_model=OwnerSessionReply, responses=UNLOCK_RESPONSES, openapi_extra=form_body(UNLOCK_FORM))
    def start_login(request: Request, fields: UnlockFieldsDep, owner_gate: OwnerGateDep) -> Response:
        """The first valid code wins: the reply is the new login, its cookie set; a refused code names why, and no CSRF is asked of it."""
        outcome = owner_gate.log_in(request, parsed(request, owner_gate, unlock_code, fields))
        if outcome.session is None:
            raise OwnerRefused(UNLOCK_REFUSALS[outcome.result])  # log_in has written its line
        reply = owner_reply(session_reply(owner_gate, outcome.session), CSRF_ONLY)
        owner_gate.set_login_cookie(reply, outcome.session)
        return reply

    @router.post("/lock", response_model=OwnerSessionReply, responses=LOCK_RESPONSES, openapi_extra=form_body(LOCK_FORM))
    def end_login(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep) -> Response:
        """Ends this login and clears its cookie."""
        owner_gate.log_out(request, owner.session)
        reply = owner_reply(LOCKED, CSRF_ONLY)
        owner_gate.clear_login_cookie(reply)
        return reply

    @router.post("/previews", response_model=PreviewReply, responses=ACTION_RESPONSES, openapi_extra=form_body(PREVIEW_FORM))
    def make_preview(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep, runner: RunnerDep) -> Response:
        """A dry run of the owner's action, and a confirm token bound to this login, this action and this preview."""
        form = parsed(request, owner_gate, owner_form, owner.fields)
        result = runner.run(form.action, dry_run=True)
        record_result(request, owner_gate, form, result)
        if result.status != "preview" or result.preview is None:
            return cli_refusal(result)
        confirm = owner_gate.confirm_for(owner.session, form.action, result.preview_digest())
        return owner_reply(PreviewReply(result=result, confirm=confirm), CONFIRM_ONLY)

    @router.post("/writes", response_model=CliResult, responses=ACTION_RESPONSES, openapi_extra=form_body(WRITE_FORM))
    def make_write(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep, runner: RunnerDep,
                   reader: ReaderDep) -> Response:
        """The confirm token is spent before the CLI runs, so a double click writes once; memory is read again after every write the
        gate admitted, before either answer, so the next read shows what the CLI saw."""
        form = parsed(request, owner_gate, owner_form, owner.fields)
        match owner_gate.take_confirm(owner.session, form.action, form.confirm):
            case "invalid":
                raise owner_gate.refuse(request, CONFIRM_REFUSED)
            case "spent":
                owner_gate.record(request, REFUSED_PREFIX + CONFIRM_SPENT.reason, kind=form.action.kind, id=form.action.target_id,
                                  rec_tag=form.action.rec_tag)
                raise OwnerRefused(CONFIRM_SPENT)
            case "fresh":
                pass
            case unexpected:
                assert_never(unexpected)  # a state this route does not know must not reach the CLI
        try:
            result = runner.run(form.action, dry_run=False)
            record_result(request, owner_gate, form, result)
        finally:
            reader.refresh_now()
        return cli_refusal(result) if result.status == "refused" else owner_reply(result)

    @router.get("/targets/{record_id}", response_model=ReplyTargetReply, responses=RECORD_PROBLEM_RESPONSES,
                dependencies=[Depends(gates.owner_target_gate)])
    def read_target(record_id: str, reader: ReaderDep) -> Response:
        """What an owner reply to this record binds to; a record nothing binds to is not found and leaves no log line."""
        target = owner_target(reader.current(), record_id)
        if target is None:
            raise HTTPException(status_code=HTTP_404_NOT_FOUND)
        return owner_reply(target, REC_TAG_ONLY)

    return router
