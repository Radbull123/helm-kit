"""One Control Plane per project and memory folder: a lock held for the life of the run, and a record beside it saying where
the run listens, which `unlock` reads to name the address its code is for."""

from __future__ import annotations

import fcntl
import hashlib
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, ValidationError

from harness_control_plane.models import FrozenModel
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.settings import MAX_PORT, WebSettings

RUN_FOLDER_NAME = "control-plane"
RUN_KEY_DIGITS = 12
RUN_FOLDER_MODE = 0o700
RUN_FILE_MODE = 0o600
LOCK_SUFFIX = ".lock"
RECORD_SUFFIX = ".json"
GATE_SUFFIX = ".gate"

RunState = Literal["not-running", "starting", "running"]


def run_key(memory_root: Path) -> str:
    """The same memory folder, however it was written on the command line, names the same run."""
    return hashlib.sha256(str(memory_root.resolve()).encode()).hexdigest()[:RUN_KEY_DIGITS]


class RunRecord(FrozenModel):
    """Where a running Control Plane listens: `ui_*` is Vite's socket, the one the browser opens; `api_*` is the API's own."""

    pid: int
    front_end_pid: int
    memory_root: Path
    ui_address: str
    ui_port: int = Field(ge=1, le=MAX_PORT)
    api_address: str
    api_port: int = Field(ge=1, le=MAX_PORT)
    started_at: datetime

    def origin(self) -> PublicOrigin:
        return PublicOrigin(port=self.ui_port)


class RunLookup(FrozenModel):
    state: RunState
    record: RunRecord | None = None


class RunGuard:
    """The lock and gate files are never unlinked or replaced, so two starts always contend for the same file; the record is
    replaced whole."""

    def __init__(self, folder: Path, memory_root: Path) -> None:
        key = run_key(memory_root)
        self.folder = folder
        self.lock_path = folder / f"{key}{LOCK_SUFFIX}"
        self.record_path = folder / f"{key}{RECORD_SUFFIX}"
        self.gate_path = folder / f"{key}{GATE_SUFFIX}"
        self.held_lock: int | None = None

    @classmethod
    def for_settings(cls, settings: WebSettings) -> Self:
        return cls(settings.project.state_dir / RUN_FOLDER_NAME, settings.memory_root)

    def acquire(self) -> bool:
        """The lock stays held until this process ends; its descriptor is not inheritable, so the front end never holds it."""
        self.folder.mkdir(mode=RUN_FOLDER_MODE, parents=True, exist_ok=True)
        lock = os.open(self.lock_path, os.O_RDWR | os.O_CREAT, RUN_FILE_MODE)
        with self._gate(fcntl.LOCK_EX):
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                os.close(lock)
                return False
            self.held_lock = lock
            self.forget()
        return True

    def record(self, run: RunRecord) -> None:
        handle, written_path = tempfile.mkstemp(dir=self.folder)
        with os.fdopen(handle, "w") as written:
            written.write(run.model_dump_json())
        os.replace(written_path, self.record_path)

    def look(self) -> RunLookup:
        """A lock nobody holds means no run, whatever record lies beside it; a held lock with no readable record is a run starting."""
        try:
            lock = os.open(self.lock_path, os.O_RDONLY)
        except FileNotFoundError:
            return RunLookup(state="not-running")
        try:
            with self._gate(fcntl.LOCK_SH):
                try:
                    fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    return self._held_run()
                fcntl.flock(lock, fcntl.LOCK_UN)  # inside the gate, so a start never finds this look holding the lock
        finally:
            os.close(lock)
        return RunLookup(state="not-running")

    def _held_run(self) -> RunLookup:
        try:
            return RunLookup(state="running", record=RunRecord.model_validate_json(self.record_path.read_bytes()))
        except (FileNotFoundError, ValidationError):
            return RunLookup(state="starting")

    def forget(self) -> None:
        self.record_path.unlink(missing_ok=True)

    @contextmanager
    def _gate(self, operation: int) -> Iterator[None]:
        """Taking the lock and deleting the record a crashed run left are one step to a reader, so it never names that run's URL."""
        gate = os.open(self.gate_path, os.O_RDWR | os.O_CREAT, RUN_FILE_MODE)
        try:
            fcntl.flock(gate, operation)
            yield
        finally:
            os.close(gate)
