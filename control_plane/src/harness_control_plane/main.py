"""The one composition root: uvicorn serves `harness_control_plane.main:app`, the same command in compose and on the host. Each
start builds that launch's parts in the lifespan, from today's settings sources, and drops them when it ends, so importing this
module reads no variable and no file; only this module builds the adapters and keeps a launch's parts."""

import asyncio
import logging
import secrets
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path

from fastapi import FastAPI
from pydantic import ConfigDict

from harness_control_plane.api.dependencies import Providers
from harness_control_plane.api.errors import install_error_handlers
from harness_control_plane.api.middleware import HostGate, PathNormaliser
from harness_control_plane.api.owner_gate import OwnerGate
from harness_control_plane.api.problems import api_openapi
from harness_control_plane.api.routers import api_routers
from harness_control_plane.chat.host_worker_agent import HostWorkerAgent
from harness_control_plane.chat.queue import CHAT_FOLDER
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.memory.checklist import HarnessChecklists
from harness_control_plane.memory.harness_digests import HarnessDigests
from harness_control_plane.memory.reader import CachedIndexReader
from harness_control_plane.memory.threads import HarnessThreads
from harness_control_plane.models import FrozenModel
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.owner.attempts import AttemptLog
from harness_control_plane.owner.keys import OwnerKey, OwnerKeySettings
from harness_control_plane.owner.runner import CliRunner
from harness_control_plane.owner.sessions import SessionStore
from harness_control_plane.owner.unlock import UnlockCodes
from harness_control_plane.services.chat import ChatService
from harness_control_plane.services.chat_port import ChatAgent
from harness_control_plane.services.digest_port import DigestReader
from harness_control_plane.services.owner_actions import OwnerActions
from harness_control_plane.services.owner_port import OwnerRunner
from harness_control_plane.services.records import RecordService
from harness_control_plane.services.waiting import WaitingService
from harness_control_plane.settings import WebSettings

LAUNCH_NONCE_BYTES = 32
WRITES_OFF_LINE = "owner writes off: key missing or too short"
LAUNCH_RUNNING = "a launch is already running on this app"
NO_LAUNCH = "no launch is running on this app"
logger = logging.getLogger("harness_control_plane")


class LaunchInputs(FrozenModel):
    """Everything a start reads from files and variables, read once and off the event loop."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    settings: WebSettings
    origin: PublicOrigin
    layout: HarnessLayout
    owner_key: OwnerKey | None
    checklists: HarnessChecklists
    threads: HarnessThreads


class LaunchParts(FrozenModel):
    """One launch's parts as assemble_launch built them; none outlives the launch."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    settings: WebSettings
    origin: PublicOrigin
    reader: CachedIndexReader
    records: RecordService
    waiting: WaitingService
    digests: DigestReader
    owner_gate: OwnerGate | None
    runner: OwnerRunner | None
    owner_actions: OwnerActions | None
    chat: ChatService | None


class LaunchSlot:
    """Where one app keeps the parts of the launch now running, from its lifespan's start to its end; one launch at a time."""

    def __init__(self) -> None:
        self.parts: LaunchParts | None = None
        self.reload_task: asyncio.Task[None] | None = None

    def fill(self, parts: LaunchParts) -> None:
        if self.parts is not None:
            raise RuntimeError(LAUNCH_RUNNING)
        self.parts = parts

    def empty(self) -> None:
        self.parts = None

    def require(self) -> LaunchParts:
        if self.parts is None:
            raise RuntimeError(NO_LAUNCH)
        return self.parts

    def origin(self) -> PublicOrigin | None:
        """HostGate's getter: None while no launch runs, and HostGate then refuses every request."""
        return None if self.parts is None else self.parts.origin


def read_launch_inputs(settings: WebSettings | None, layout: HarnessLayout | None) -> LaunchInputs:
    """An unset HARNESS_WEB_PORT is refused by PublicOrigin, naming `port`; a broken settings file by its own sentence."""
    chosen_layout = layout if layout is not None else HarnessLayout.of_this_copy()
    chosen = settings if settings is not None else WebSettings.for_copy(chosen_layout, Path.home())
    owner_key = OwnerKeySettings.from_workspace(chosen.workspace_root).owner_key()
    origin = PublicOrigin(port=chosen.port)  # an unset port is refused before harness_core is imported
    return LaunchInputs(settings=chosen, origin=origin, layout=chosen_layout, owner_key=owner_key,
                        checklists=HarnessChecklists.load(chosen.memory_root), threads=HarnessThreads.load(chosen.memory_root))


def assemble_launch(inputs: LaunchInputs, reader: CachedIndexReader, runner: OwnerRunner | None, clock: Callable[[], float],
                    chat_agent: ChatAgent | None) -> LaunchParts:
    """Fresh launch keys each start: a restart ends the login and every CSRF and confirm token."""
    settings, owner_key = inputs.settings, inputs.owner_key
    owner_gate: OwnerGate | None = None
    owner_actions: OwnerActions | None = None
    chat: ChatService | None = None
    chosen_runner = runner
    if owner_key is None:
        logger.warning(WRITES_OFF_LINE)
    else:
        launch_keys = owner_key.for_launch(secrets.token_bytes(LAUNCH_NONCE_BYTES))
        log = AttemptLog(settings.project.state_dir, clock)  # one log and one lock for the gate and the actions: no lines interleave
        owner_gate = OwnerGate(sessions=SessionStore(launch_keys.session, started_at=clock()), keys=launch_keys,
                               codes=UnlockCodes(owner_key), log=log, clock=clock, origin=inputs.origin)
        chosen_runner = runner if runner is not None else CliRunner(owner_key, settings.memory_root, harness_py=inputs.layout.harness_py)
        owner_actions = OwnerActions(runner=chosen_runner, reader=reader, confirm_key=launch_keys.confirm, log=log, clock=clock)
        agent = chat_agent if chat_agent is not None else HostWorkerAgent(settings.project.state_dir / CHAT_FOLDER)
        chat = ChatService(agent=agent, runner=chosen_runner, reader=reader, log=log, settings=settings, clock=clock)
    return LaunchParts(settings=settings, origin=inputs.origin, reader=reader,
                       records=RecordService(reader, settings.memory_root.name, inputs.checklists, inputs.threads),
                       waiting=WaitingService(reader, inputs.threads),
                       digests=HarnessDigests(inputs.checklists.rule, settings.memory_root, clock),
                       owner_gate=owner_gate, runner=chosen_runner, owner_actions=owner_actions, chat=chat)


def providers_over(slot: LaunchSlot) -> Providers:
    """Each provider hands a route one part of the launch now running; HostGate has refused every request while none runs."""
    async def settings() -> WebSettings:
        return slot.require().settings

    async def records() -> RecordService:
        return slot.require().records

    async def waiting() -> WaitingService:
        return slot.require().waiting

    async def digests() -> DigestReader:
        return slot.require().digests

    async def owner_gate() -> OwnerGate | None:
        return slot.require().owner_gate

    async def owner_actions() -> OwnerActions | None:
        return slot.require().owner_actions

    async def chat() -> ChatService | None:
        return slot.require().chat

    return Providers(settings=settings, records=records, waiting=waiting, digests=digests, owner_gate=owner_gate,
                     owner_actions=owner_actions, chat=chat)


def create_app(settings: WebSettings | None = None, *, layout: HarnessLayout | None = None, runner: OwnerRunner | None = None,
               clock: Callable[[], float] = time.time, slot: LaunchSlot | None = None, chat_agent: ChatAgent | None = None) -> FastAPI:
    """One app. Production passes nothing; a test passes its settings, layout, runner, clock or slot."""
    launch_slot = slot if slot is not None else LaunchSlot()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """A start that raises here is refused by uvicorn before it accepts a connection."""
        inputs = await asyncio.to_thread(read_launch_inputs, settings, layout)
        reader = await CachedIndexReader.open(inputs.settings, clock)
        parts = assemble_launch(inputs, reader, runner, clock, chat_agent)
        launch_slot.fill(parts)  # before `try`, so a refused second start cannot empty the running launch's slot
        reload_task: asyncio.Task[None] | None = None
        try:
            if inputs.settings.refresh_seconds > 0:
                reload_task = asyncio.create_task(reader.refresh_every_interval())
            launch_slot.reload_task = reload_task  # this launch's task or None, never an earlier launch's
            yield
        finally:
            if reload_task is not None:
                reload_task.cancel()
                await asyncio.wait({reload_task})
            if parts.runner is not None:  # None only without a key, and then every write route answers 405
                await parts.runner.finish_writes()
            launch_slot.empty()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False, lifespan=lifespan)
    app.openapi = partial(api_openapi, app)  # type: ignore[method-assign]
    install_error_handlers(app)
    for router in api_routers(providers_over(launch_slot)):
        app.include_router(router)
    app.add_middleware(HostGate, origin_of=launch_slot.origin)
    app.add_middleware(PathNormaliser)  # added last, so it runs first
    return app


app = create_app()
