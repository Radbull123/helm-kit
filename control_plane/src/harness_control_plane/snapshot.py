"""Keeps one Snapshot for many requests. A background thread checks memory for changes and swaps in a new one; a request never waits for a reload.

A Snapshot is everything one read of memory yields, the waiting queue included, so a page builds it once per reload rather than once per use.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Protocol

from harness_control_plane.memory.created import FeatureDates
from harness_control_plane.memory.graph import MemoryIndex
from harness_control_plane.memory.loader import IndexLoader
from harness_control_plane.models import FrozenModel
from harness_control_plane.settings import IdVocabulary, WebSettings
from harness_control_plane.views.queue import WaitingBuilder, WaitingItem
from harness_control_plane.views.repository import RecordRepository

STAMP_FORMAT = "%Y-%m-%d %H:%M:%S"
STOP_JOIN_SECONDS = 5.0


class ReloadFailure(FrozenModel):
    at: float
    error_name: str


class Loader(Protocol):
    def fingerprint(self) -> object: ...

    def load(self, full: bool = False) -> MemoryIndex: ...


def stamp_text(moment: float) -> str:
    return time.strftime(STAMP_FORMAT, time.localtime(moment))


class Snapshot(FrozenModel):
    """`failure` is set while the last check failed: the index shown is then the one read at `loaded_at`."""

    repository: RecordRepository
    waiting: list[WaitingItem]
    loaded_at: float
    failure: ReloadFailure | None = None

    def failure_note(self) -> str:
        if self.failure is None:
            return ""
        return f"Memory could not be re-read at {stamp_text(self.failure.at)} ({self.failure.error_name}). Showing the copy read at {stamp_text(self.loaded_at)}."


class SnapshotBuilder:
    def __init__(self, loader: Loader, clock: Callable[[], float]) -> None:
        self.loader = loader
        self.clock = clock

    def fingerprint(self) -> object:
        return self.loader.fingerprint()

    def build(self, full: bool = False) -> Snapshot:
        repository = RecordRepository(index=self.loader.load(full))
        return Snapshot(repository=repository, waiting=WaitingBuilder(repository).build(), loaded_at=self.clock())


class IndexCache:
    """`current()` only returns the snapshot. `refresh_now()` is one change check plus, when something changed, one reload; the refresher thread calls it every `refresh_seconds`."""

    def __init__(self, settings: WebSettings, loader: Loader | None = None, clock: Callable[[], float] = time.time) -> None:
        self.refresh_seconds = settings.refresh_seconds
        self.clock = clock
        loader = loader if loader is not None else IndexLoader(settings.memory_root, IdVocabulary.from_settings(settings), FeatureDates(settings.git_timeout_seconds))
        self.builder = SnapshotBuilder(loader, clock)
        self.lock = threading.Lock()
        self.reload_lock = threading.Lock()
        self.stop_requested = threading.Event()
        self.thread: threading.Thread | None = None
        self.fingerprint = self.builder.fingerprint()
        self.snapshot = self.builder.build()
        self.checked_at = self.snapshot.loaded_at

    def current(self) -> Snapshot:
        """With a live refresher this is a plain read. Without one (lifespan off) the request that finds the snapshot due checks, unless another request already is."""
        if self.refresh_seconds == 0:
            with self.reload_lock:
                self.check_and_reload(full=True)
        elif not self.refresher_alive() and self.clock() - self.checked_at >= self.refresh_seconds:
            self.refresh_now(wait=False)
        return self.snapshot

    def refresh_now(self, wait: bool = True) -> None:
        """Skips quietly when `wait` is false and a reload is already running."""
        if not self.reload_lock.acquire(blocking=wait):
            return
        try:
            self.check_and_reload(full=False)
        finally:
            self.reload_lock.release()

    def check_and_reload(self, full: bool) -> None:
        """A failed check or reload (any error: a half-written file, a full disk) keeps the last good snapshot and is retried on the next call."""
        try:
            fingerprint = self.builder.fingerprint()
            changed = full or fingerprint != self.fingerprint
            built = self.builder.build(full) if changed else None
        except Exception as error:
            with self.lock:
                self.snapshot = self.snapshot.model_copy(update={"failure": ReloadFailure(at=self.clock(), error_name=type(error).__name__)})
                self.checked_at = self.clock()
            return
        with self.lock:
            if built is not None:
                self.snapshot, self.fingerprint = built, fingerprint
            else:
                self.snapshot = self.snapshot.model_copy(update={"loaded_at": self.clock(), "failure": None})
            self.checked_at = self.snapshot.loaded_at

    def refresher_alive(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def start(self) -> None:
        if self.refresh_seconds == 0 or self.refresher_alive():
            return
        self.stop_requested.clear()
        self.thread = threading.Thread(target=self.refresh_until_stopped, name="memory-refresher", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_requested.set()
        if self.thread is not None:
            self.thread.join(STOP_JOIN_SECONDS)

    def refresh_until_stopped(self) -> None:
        while not self.stop_requested.wait(self.refresh_seconds):
            self.refresh_now()
