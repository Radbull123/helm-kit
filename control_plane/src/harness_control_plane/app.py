"""The FastAPI app the launcher serves behind Vite, and `harness web check` asks in-process."""

from __future__ import annotations

import logging
import secrets
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial

from fastapi import FastAPI

from harness_control_plane.api.owner_routes import owner_api_router
from harness_control_plane.api.problems import api_openapi
from harness_control_plane.api.routes import api_router as record_api_router
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.memory.cache import IndexCache
from harness_control_plane.memory.redact import scrub
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.owner.attempts import AttemptLog
from harness_control_plane.owner.gate import OwnerGate
from harness_control_plane.owner.keys import OwnerKey, OwnerKeySettings
from harness_control_plane.owner.runner import CliRunner, OwnerRunner
from harness_control_plane.owner.sessions import SessionStore
from harness_control_plane.owner.unlock import UnlockCodes
from harness_control_plane.screens.pages import PageDrawer
from harness_control_plane.settings import WebSettings
from harness_control_plane.web.errors import install_error_handlers
from harness_control_plane.web.gates import HostGate, PathNormaliser
from harness_control_plane.web.owner_routes import owner_router, unlock_router
from harness_control_plane.web.page_routes import page_router

LAUNCH_NONCE_BYTES = 32
WRITES_OFF_LINE = "owner writes off: key missing or too short"
logger = logging.getLogger("harness_control_plane")


def owner_gate_for(owner_key: OwnerKey, settings: WebSettings, origin: PublicOrigin, clock: Callable[[], float]) -> OwnerGate:
    """Fresh launch keys each start: a restart ends the login and every CSRF and confirm token."""
    launch_keys = owner_key.for_launch(secrets.token_bytes(LAUNCH_NONCE_BYTES))
    return OwnerGate(sessions=SessionStore(launch_keys.session, started_at=clock()), keys=launch_keys, codes=UnlockCodes(owner_key),
                     log=AttemptLog(settings.workspace_root), clock=clock, origin=origin)


@asynccontextmanager
async def refresher_lifespan(app: FastAPI) -> AsyncIterator[None]:
    """The memory refresher runs for as long as the server does."""
    cache: IndexCache = app.state.cache
    cache.start()
    try:
        yield
    finally:
        cache.stop()


def create_app(settings: WebSettings, origin: PublicOrigin, *, layout: HarnessLayout, runner: OwnerRunner | None = None,
               clock: Callable[[], float] = time.time) -> FastAPI:
    """One app from one settings object; tests pass their own runner and clock.

    The public origin is the port the browser opens, Vite's, never the API socket's own.
    """
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False, lifespan=refresher_lifespan)
    app.openapi = partial(api_openapi, app)  # type: ignore[method-assign]
    app.state.settings = settings
    app.state.origin = origin
    app.state.cache = IndexCache(settings)
    app.state.drawer = PageDrawer(settings.pr_url_base, memory_name=scrub(settings.memory_root.name))
    owner_key = OwnerKeySettings.from_workspace(settings.workspace_root).owner_key()
    app.state.owner_gate = owner_gate_for(owner_key, settings, origin, clock) if owner_key is not None else None
    app.state.runner = runner if runner is not None or owner_key is None else CliRunner(owner_key, settings.memory_root, harness_py=layout.harness_py)
    if owner_key is None:
        logger.warning(WRITES_OFF_LINE)
    install_error_handlers(app)
    app.include_router(page_router)
    app.include_router(record_api_router)
    app.include_router(owner_api_router)
    app.include_router(unlock_router)
    app.include_router(owner_router)
    app.add_middleware(HostGate, origin=origin)
    app.add_middleware(PathNormaliser)
    return app
