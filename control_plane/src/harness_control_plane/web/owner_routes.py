"""The owner routes: unlock (a typed code), preview, write and lock. Writes go only through the CLI runner."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.responses import RedirectResponse

from harness_control_plane.contract import PAGE_SECURITY_HEADERS
from harness_control_plane.memory.cache import IndexCache
from harness_control_plane.owner.forms import FormRefused, OwnerForm, owner_form, unlock_code
from harness_control_plane.owner.gate import COOKIE_NAME, HTTP_BAD_REQUEST, HTTP_FORBIDDEN, OwnerGate, server_port
from harness_control_plane.owner.keys import ENV_FILE_NAME, OWNER_HOST_NAME
from harness_control_plane.owner.runner import CliResult
from harness_control_plane.owner.sessions import LOGIN_MAX_SECONDS, OwnerSession, UnlockResult
from harness_control_plane.screens import owner_pages
from harness_control_plane.screens.owner_pages import OwnerAccess
from harness_control_plane.screens.pages import Drawn
from harness_control_plane.screens.waiting import type_label_of
from harness_control_plane.settings import WebSettings, shown_from_home
from harness_control_plane.web.errors import framed_page
from harness_control_plane.web.write_gate import OwnerGateDep, OwnerRequestDep, RunnerDep, UnlockFieldsDep, owner_gate_of, unlock_gate, write_gate

HTTP_CONFLICT = 409
HTTP_SEE_OTHER = 303
HTTP_NOT_FOUND = 404
REASON_LIMIT = 200
ENDS_AT_FORMAT = "%Y-%m-%d %H:%M UTC"
UNLOCK_STATUS: dict[UnlockResult, int] = {"granted": 200, "login-active": HTTP_CONFLICT, "malformed": HTTP_BAD_REQUEST,
                                          "used": HTTP_FORBIDDEN, "expired": HTTP_FORBIDDEN, "forged": HTTP_FORBIDDEN}

owner_router = APIRouter(prefix="/owner", dependencies=[Depends(write_gate)], include_in_schema=False)
unlock_router = APIRouter(prefix="/owner", include_in_schema=False)


def owner_page(request: Request, drawn: Drawn, status_code: int = 200) -> Response:
    return framed_page(request, drawn, None, status_code)


def ends_at(session: OwnerSession) -> str:
    return datetime.fromtimestamp(session.created + LOGIN_MAX_SECONDS, UTC).strftime(ENDS_AT_FORMAT)


def unlock_href(request: Request) -> str:
    return f"http://{OWNER_HOST_NAME}:{server_port(request)}/owner/unlock"


def owner_access_of(request: Request) -> OwnerAccess:
    """Read on every /waiting request: buttons only for the live login, and only on the owner host."""
    owner_gate = owner_gate_of(request)
    if owner_gate is None:
        settings: WebSettings = request.app.state.settings
        return OwnerAccess(state="off", env_file=shown_from_home(settings.workspace_root / ENV_FILE_NAME))
    session = owner_gate.session_of(request)
    if session is None:
        return OwnerAccess(state="locked", unlock_href=unlock_href(request))
    return OwnerAccess(state="unlocked", csrf=owner_gate.csrf_for(session), ends_at=ends_at(session))


def parsed[Parsed](request: Request, owner_gate: OwnerGate, parse: Callable[[dict[str, str]], Parsed], fields: dict[str, str]) -> Parsed:
    """A body that is not exactly one well-formed form is a logged 400."""
    try:
        return parse(fields)
    except FormRefused as error:
        raise owner_gate.refuse(request, HTTP_BAD_REQUEST, "form") from error


def record_result(request: Request, owner_gate: OwnerGate, form: OwnerForm, result: CliResult) -> None:
    outcome = f"refused: {result.reason[:REASON_LIMIT]}" if result.status == "refused" else result.status
    owner_gate.record(request, outcome, kind=form.action.kind, id=form.action.target_id, rec_tag=form.action.rec_tag, commits=result.commits)


@unlock_router.get("/unlock")
def unlock_form(request: Request, owner_gate: OwnerGateDep) -> Response:
    return owner_page(request, owner_pages.draw_unlock_form(owner_gate.on_owner_host(request), unlock_href(request)))


@unlock_router.post("/unlock", dependencies=[Depends(unlock_gate)])
def unlock(request: Request, fields: UnlockFieldsDep, owner_gate: OwnerGateDep) -> Response:
    """The first valid code wins; the reply is a page, not a redirect, so the Strict cookie is sent on the next same-site click."""
    outcome = owner_gate.log_in(request, parsed(request, owner_gate, unlock_code, fields))
    session = outcome.session
    response = owner_page(request, owner_pages.draw_unlock_outcome(outcome.result, ends_at(session) if session else ""), UNLOCK_STATUS[outcome.result])
    if session is not None:
        response.set_cookie(COOKIE_NAME, owner_gate.cookie_for(session), path="/", httponly=True, samesite="strict")
    return response


@owner_router.post("/preview")
def preview(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep, runner: RunnerDep) -> Response:
    form = parsed(request, owner_gate, owner_form, owner.fields)
    result = runner.run(form.action, dry_run=True)
    record_result(request, owner_gate, form, result)
    if result.status != "preview" or result.preview is None:
        return owner_page(request, owner_pages.draw_cli_result(form.action, result), HTTP_CONFLICT)
    confirm = owner_gate.confirm_for(owner.session, form.action, result.preview_digest())
    cache: IndexCache = request.app.state.cache
    type_label = type_label_of(cache.current(), form.action.target_id, is_verdict=form.action.kind == "verdict")
    return owner_page(request, owner_pages.draw_preview(form.action, result, owner_gate.csrf_for(owner.session), confirm, type_label))


@owner_router.post("/write")
def write(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep, runner: RunnerDep) -> Response:
    """The confirm token is spent before the CLI runs, so a double click or a reload writes once; the reply is a 303 to a GET page."""
    form = parsed(request, owner_gate, owner_form, owner.fields)
    match owner_gate.take_confirm(owner.session, form.action, form.confirm):
        case "invalid":
            raise owner_gate.refuse(request, HTTP_FORBIDDEN, "confirm")
        case "spent":
            owner_gate.record(request, "refused: confirm spent", kind=form.action.kind, id=form.action.target_id, rec_tag=form.action.rec_tag)
            return owner_page(request, owner_pages.draw_spent_confirm(form.action), HTTP_CONFLICT)
        case "fresh":
            pass
    result = runner.run(form.action, dry_run=False)
    record_result(request, owner_gate, form, result)
    cache: IndexCache = request.app.state.cache
    cache.refresh_now()
    result_id = owner_gate.keep_result(owner.session, form.action, result)
    return RedirectResponse(f"/owner/result/{result_id}", status_code=HTTP_SEE_OTHER, headers=PAGE_SECURITY_HEADERS)


@unlock_router.get("/result/{result_id}")
def result_page(request: Request, result_id: str, owner_gate: OwnerGateDep) -> Response:
    """Shown only to the login that wrote it, on the owner host; anything else is the plain not-found page."""
    kept = owner_gate.kept_result(request, result_id)
    if kept is None:
        raise HTTPException(status_code=HTTP_NOT_FOUND)
    return owner_page(request, owner_pages.draw_cli_result(kept.action, kept.result), HTTP_CONFLICT if kept.result.status == "refused" else 200)


@owner_router.post("/lock")
def lock(request: Request, owner: OwnerRequestDep, owner_gate: OwnerGateDep) -> Response:
    owner_gate.log_out(request, owner.session)
    response = owner_page(request, owner_pages.draw_locked())
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="strict")
    return response
