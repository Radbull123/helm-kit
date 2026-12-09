"""Serves one MemoryIndex for many requests and swaps in a new one when memory changes. Every check and re-read of files and git
runs in a worker thread, one at a time, and its outcome is applied on the event loop before the next may start."""

import asyncio
import time
from collections.abc import Callable
from functools import partial
from typing import Protocol, Self

from pydantic import ConfigDict

from harness_control_plane.memory.created import FeatureDates
from harness_control_plane.memory.loader import IndexLoader
from harness_control_plane.models import FrozenModel
from harness_control_plane.offloop import run_locked
from harness_control_plane.services.memory_port import MemoryIndex, ReadStatus, ReloadFailure
from harness_control_plane.settings import IdVocabulary, WebSettings


class Loader(Protocol):
    def fingerprint(self) -> object: ...

    def load(self, full: bool = False) -> MemoryIndex: ...


class Unchanged(FrozenModel):
    """The change check found nothing new."""


class Read(FrozenModel):
    """A fresh snapshot, and the fingerprint it was read at."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    index: MemoryIndex
    fingerprint: object


class Failed(FrozenModel):
    """The check or the re-read raised; the last good snapshot stays."""

    error_name: str


ReadOutcome = Unchanged | Read | Failed


def first_read(loader: Loader) -> Read:
    fingerprint = loader.fingerprint()
    return Read(index=loader.load(), fingerprint=fingerprint)


class CachedIndexReader:
    """The memory reader the app runs on: `current()` answers from one snapshot; `refresh()` is one change check plus, when something
    changed, one re-read."""

    def __init__(self, loader: Loader, refresh_seconds: float, clock: Callable[[], float], first: Read) -> None:
        self.loader = loader
        self.refresh_seconds = refresh_seconds
        self.clock = clock
        self.index = first.index
        self.fingerprint = first.fingerprint
        self.loaded_at = clock()
        self.failure: ReloadFailure | None = None
        self.lock = asyncio.Lock()

    @classmethod
    async def open(cls, settings: WebSettings, clock: Callable[[], float] = time.time, loader: Loader | None = None) -> Self:
        """The first read, in a worker thread; an error in it refuses the start."""
        chosen = loader if loader is not None else IndexLoader(settings.memory_root, IdVocabulary.from_settings(settings),
                                                               FeatureDates(settings.git_timeout_seconds))
        return cls(chosen, settings.refresh_seconds, clock, await asyncio.to_thread(first_read, chosen))

    async def current(self) -> MemoryIndex:
        """With refresh_seconds 0 every request reads memory again, fully, first; otherwise the snapshot as it stands."""
        if self.refresh_seconds == 0:
            await self.check(full=True)
        return self.index

    async def refresh(self) -> None:
        await self.check(full=False)

    def status(self) -> ReadStatus:
        return ReadStatus(loaded_at=self.loaded_at, failure=self.failure)

    async def refresh_every_interval(self) -> None:
        """The reload task the lifespan starts and cancels; a failed re-read is recorded, never raised."""
        while True:
            await asyncio.sleep(self.refresh_seconds)
            await self.refresh()

    async def check(self, full: bool) -> None:
        await run_locked(self.lock, partial(self.read_if_changed, full), self.apply)

    def read_if_changed(self, full: bool) -> ReadOutcome:
        """In a worker thread, under the lock. Any error (a half-written file, a full disk) is an outcome, so the last good snapshot stays."""
        try:
            fingerprint = self.loader.fingerprint()
            if not full and fingerprint == self.fingerprint:
                return Unchanged()
            return Read(index=self.loader.load(full), fingerprint=fingerprint)
        except Exception as error:
            return Failed(error_name=type(error).__name__)

    def apply(self, outcome: ReadOutcome) -> None:
        """On the event loop, still under the lock: every change to the reader's state happens here."""
        now = self.clock()
        match outcome:
            case Failed(error_name=error_name):
                self.failure = ReloadFailure(at=now, error_name=error_name)
                return
            case Read(index=index, fingerprint=fingerprint):
                self.index, self.fingerprint = index, fingerprint
            case Unchanged():
                pass
        self.loaded_at = now
        self.failure = None
