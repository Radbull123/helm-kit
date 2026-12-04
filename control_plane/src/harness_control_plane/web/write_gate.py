"""The gates the owner routes depend on, kept in one module so each route reaches the OwnerGate the same way: the write gate (405
without an owner key), the runner (405 without one), the unlock gate and the reads (404 without an owner key, then the read checks)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from harness_control_plane.owner.gate import SESSION_REFUSED, OwnerGate, OwnerRequest
from harness_control_plane.owner.runner import OwnerRunner
from harness_control_plane.owner.sessions import OwnerSession

METHOD_NOT_ALLOWED = 405
NOT_FOUND = 404
ALLOWED_METHODS = "GET"


def writes_not_enabled() -> HTTPException:
    return HTTPException(status_code=METHOD_NOT_ALLOWED, detail="writes are not enabled", headers={"Allow": ALLOWED_METHODS})


def owner_gate_of(request: Request) -> OwnerGate | None:
    return getattr(request.app.state, "owner_gate", None)


async def write_gate(request: Request) -> OwnerRequest:
    owner_gate = owner_gate_of(request)
    if owner_gate is None:
        raise writes_not_enabled()
    return await owner_gate.admit(request)


def require_owner_gate(request: Request) -> OwnerGate:
    """Without an owner key the unlock pages do not exist."""
    owner_gate = owner_gate_of(request)
    if owner_gate is None:
        raise HTTPException(status_code=NOT_FOUND)
    return owner_gate


async def unlock_gate(request: Request) -> dict[str, str]:
    return await require_owner_gate(request).admit_unlock(request)


def owner_read_gate(request: Request) -> OwnerGate:
    """The owner reads: none without an owner key, else only a same-origin fetch on the owner host."""
    owner_gate = require_owner_gate(request)
    owner_gate.check_read(request)
    return owner_gate


def owner_runner(request: Request) -> OwnerRunner:
    """An app with an owner key but no runner, as `harness web check` builds it, logs in and locks but runs no action."""
    runner = request.app.state.runner
    if runner is None:
        raise writes_not_enabled()
    return runner


OwnerRequestDep = Annotated[OwnerRequest, Depends(write_gate)]
RunnerDep = Annotated[OwnerRunner, Depends(owner_runner)]
UnlockFieldsDep = Annotated[dict[str, str], Depends(unlock_gate)]
OwnerGateDep = Annotated[OwnerGate, Depends(require_owner_gate)]
OwnerReadDep = Annotated[OwnerGate, Depends(owner_read_gate)]


def owner_target_gate(request: Request, owner_gate: OwnerReadDep) -> OwnerSession:
    """The target read answers the live login only, as the pages drew a reply block only for an unlocked owner."""
    session = owner_gate.session_of(request)
    if session is None:
        raise owner_gate.refuse(request, SESSION_REFUSED)
    return session
