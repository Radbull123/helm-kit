"""What the routes depend on: the providers main.py binds over a launch, and the owner gates built on them, so every route reaches
the launch's OwnerGate the same way: the write gate (405 without an owner key), the unlock gate and the reads (404 without one,
then the read checks)."""

from collections.abc import Awaitable, Callable
from typing import Annotated, Never, Self

from fastapi import Depends, HTTPException, Request

from harness_control_plane.api.owner_gate import SESSION_REFUSED, OwnerGate, OwnerRequest
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.sessions import OwnerSession
from harness_control_plane.owner.transport import CHAT_MAX_BODY_BYTES
from harness_control_plane.services.chat import ChatService
from harness_control_plane.services.digest_port import DigestReader
from harness_control_plane.services.owner_actions import OwnerActions
from harness_control_plane.services.records import RecordService
from harness_control_plane.services.waiting import WaitingService
from harness_control_plane.settings import WebSettings

METHOD_NOT_ALLOWED = 405
NOT_FOUND = 404
ALLOWED_METHODS = "GET"
UNBOUND = "these providers serve no launch: they build the API document and are never called"


class Providers(FrozenModel):
    """One coroutine per part of a launch, which main.py binds over its slot and the routers depend on."""

    settings: Callable[[], Awaitable[WebSettings]]
    records: Callable[[], Awaitable[RecordService]]
    waiting: Callable[[], Awaitable[WaitingService]]
    digests: Callable[[], Awaitable[DigestReader]]
    owner_gate: Callable[[], Awaitable[OwnerGate | None]]
    owner_actions: Callable[[], Awaitable[OwnerActions | None]]
    chat: Callable[[], Awaitable[ChatService | None]]

    @classmethod
    def unbound(cls) -> Self:
        """For the API document and the tests that read the routes: building a router calls no provider."""
        async def no_launch() -> Never:
            raise RuntimeError(UNBOUND)

        return cls(settings=no_launch, records=no_launch, waiting=no_launch, digests=no_launch, owner_gate=no_launch,
                   owner_actions=no_launch, chat=no_launch)


class GateDependencies(FrozenModel):
    """The owner gates and the owner-actions dependency, built over one set of providers."""

    write_gate: Callable[..., Awaitable[OwnerRequest]]
    chat_write_gate: Callable[..., Awaitable[OwnerRequest]]
    require_owner_gate: Callable[..., Awaitable[OwnerGate]]
    unlock_gate: Callable[..., Awaitable[dict[str, str]]]
    owner_read_gate: Callable[..., Awaitable[OwnerGate]]
    owner_target_gate: Callable[..., Awaitable[OwnerSession]]
    owner_actions: Callable[..., Awaitable[OwnerActions]]
    chat_service: Callable[..., Awaitable[ChatService]]


def writes_not_enabled() -> HTTPException:
    return HTTPException(status_code=METHOD_NOT_ALLOWED, detail="writes are not enabled", headers={"Allow": ALLOWED_METHODS})


def gate_dependencies(providers: Providers) -> GateDependencies:
    LaunchGate = Annotated[OwnerGate | None, Depends(providers.owner_gate)]  # None on a launch without an owner key

    async def write_gate(request: Request, owner_gate: LaunchGate) -> OwnerRequest:
        if owner_gate is None:
            raise writes_not_enabled()
        return await owner_gate.admit(request)

    async def chat_write_gate(request: Request, owner_gate: LaunchGate) -> OwnerRequest:
        """The chat route's own body limit; every other owner POST keeps MAX_BODY_BYTES."""
        if owner_gate is None:
            raise writes_not_enabled()
        return await owner_gate.admit(request, CHAT_MAX_BODY_BYTES)

    async def require_owner_gate(owner_gate: LaunchGate) -> OwnerGate:
        """Without an owner key the unlock route and the owner reads do not exist."""
        if owner_gate is None:
            raise HTTPException(status_code=NOT_FOUND)
        return owner_gate

    KnownGate = Annotated[OwnerGate, Depends(require_owner_gate)]

    async def unlock_gate(request: Request, owner_gate: KnownGate) -> dict[str, str]:
        return await owner_gate.admit_unlock(request)

    async def owner_read_gate(request: Request, owner_gate: KnownGate) -> OwnerGate:
        """The owner reads: none without an owner key, else only a same-origin fetch on the owner host."""
        await owner_gate.check_read(request)
        return owner_gate

    async def owner_target_gate(request: Request, owner_gate: Annotated[OwnerGate, Depends(owner_read_gate)]) -> OwnerSession:
        """The target read answers the live login only: a reply is offered only to an unlocked owner."""
        session = owner_gate.session_of(request)
        if session is None:
            raise await owner_gate.refuse(request, SESSION_REFUSED)
        return session

    async def owner_actions(actions: Annotated[OwnerActions | None, Depends(providers.owner_actions)]) -> OwnerActions:
        """Each action route lists the write gate first, and FastAPI resolves them in that order, so on a launch without a key the
        gate answers 405 before this runs; a route that lists them the other way round gets the same 405 here."""
        if actions is None:
            raise writes_not_enabled()
        return actions

    async def chat_service(chat: Annotated[ChatService | None, Depends(providers.chat)]) -> ChatService:
        """Each chat route lists its gate first, so on a launch without a key the gate has answered before this runs."""
        if chat is None:
            raise writes_not_enabled()
        return chat

    return GateDependencies(write_gate=write_gate, chat_write_gate=chat_write_gate, require_owner_gate=require_owner_gate,
                            unlock_gate=unlock_gate, owner_read_gate=owner_read_gate, owner_target_gate=owner_target_gate,
                            owner_actions=owner_actions, chat_service=chat_service)
