"""Keeps one MemoryIndex for many requests. A background thread checks memory for changes and swaps in a new index; a request never waits for a reload."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import NamedTuple, Protocol

from harness_control_plane.memory.created import FeatureDates
from harness_control_plane.memory.graph import MemoryIndex
from harness_control_plane.memory.loader import IndexLoader
from harness_control_plane.settings import IdVocabulary, WebSettings

STAMP_FORMAT = "%Y-%m-%d %H:%M:%S"
STOP_JOIN_SECONDS = 5.0


class ReloadFailure(NamedTuple):
    at: float
    error_name: str


class Loader(Protocol):
    def fingerprint(self) -> object: ...

    def load(self, full: bool = False) -> MemoryIndex: ...


def stamp_text(moment: float) -> str:
    return time.strftime(STAMP_FORMAT, time.localtime(moment))


class IndexCache:
    """`current()` only returns the index. `refresh_now()` is one change check plus, when something changed, one reload; the refresher thread calls it every `refresh_seconds`."""

    def __init__(self, settings: WebSettings, loader: Loader | None = None, clock: Callable[[], float] = time.time) -> None:
        self.refresh_seconds = settings.refresh_seconds
        self.clock = clock
        self.loader = loader if loader is not None else IndexLoader(settings.memory_root, IdVocabulary.from_settings(settings), FeatureDates(settings.git_timeout_seconds))
        self.lock = threading.Lock()
        self.reload_lock = threading.Lock()
        self.stop_requested = threading.Event()
        self.thread: threading.Thread | None = None
        self.fingerprint = self.loader.fingerprint()
        self.index = self.loader.load()
        self.loaded_at = self.checked_at = clock()
        self.failure: ReloadFailure | None = None

    def current(self) -> MemoryIndex:
        """With a live refresher this is a plain read. Without one (lifespan off) the request that finds the index due checks, unless another request already is."""
        if self.refresh_seconds == 0:
            with self.reload_lock:
                self.check_and_reload(full=True)
        elif not self.refresher_alive() and self.clock() - self.checked_at >= self.refresh_seconds:
            self.refresh_now(wait=False)
        return self.index

    def refresh_now(self, wait: bool = True) -> None:
        """Skips quietly when `wait` is false and a reload is already running."""
        if not self.reload_lock.acquire(blocking=wait):
            return
        try:
            self.check_and_reload(full=False)
        finally:
            self.reload_lock.release()

    def check_and_reload(self, full: bool) -> None:
        """A failed check or reload (any error: a half-written file, a full disk) keeps the last good index and is retried on the next call."""
        try:
            fingerprint = self.loader.fingerprint()
            changed = full or fingerprint != self.fingerprint
            index = self.loader.load(full) if changed else None
        except Exception as error:
            with self.lock:
                self.failure = ReloadFailure(self.clock(), type(error).__name__)
                self.checked_at = self.clock()
            return
        with self.lock:
            if index is not None:
                self.index, self.fingerprint = index, fingerprint
            self.loaded_at = self.checked_at = self.clock()
            self.failure = None

    def failure_note(self) -> str:
        failure = self.failure
        if failure is None:
            return ""
        return f"Memory could not be re-read at {stamp_text(failure.at)} ({failure.error_name}). Showing the copy read at {stamp_text(self.loaded_at)}."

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
