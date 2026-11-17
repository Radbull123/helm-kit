"""The one gate every write route depends on: FastAPI's 405 without an owner key, else the OwnerGate checks."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from harness_control_plane.owner.gate import OwnerGate, OwnerRequest
from harness_control_plane.owner.runner import OwnerRunner
from harness_control_plane.web.services import services_of

METHOD_NOT_ALLOWED = 405
NOT_FOUND = 404
ALLOWED_METHODS = "GET"


def owner_gate_of(request: Request) -> OwnerGate | None:
    return services_of(request).owner_gate


def writes_off() -> HTTPException:
    return HTTPException(status_code=METHOD_NOT_ALLOWED, detail="writes are not enabled", headers={"Allow": ALLOWED_METHODS})


async def write_gate(request: Request) -> OwnerRequest:
    owner_gate = owner_gate_of(request)
    if owner_gate is None:
        raise writes_off()
    return await owner_gate.admit(request)


def require_owner_gate(request: Request) -> OwnerGate:
    """Without an owner key the unlock pages do not exist."""
    owner_gate = owner_gate_of(request)
    if owner_gate is None:
        raise HTTPException(status_code=NOT_FOUND)
    return owner_gate


async def unlock_gate(request: Request) -> dict[str, str]:
    return await require_owner_gate(request).admit_unlock(request)


def owner_runner(request: Request) -> OwnerRunner:
    """Only routes behind write_gate ask, and an owner key that made the gate also made the runner; without one, writes are off."""
    runner = services_of(request).runner
    if runner is None:
        raise writes_off()
    return runner


OwnerRequestDep = Annotated[OwnerRequest, Depends(write_gate)]
RunnerDep = Annotated[OwnerRunner, Depends(owner_runner)]
UnlockFieldsDep = Annotated[dict[str, str], Depends(unlock_gate)]
OwnerGateDep = Annotated[OwnerGate, Depends(require_owner_gate)]
