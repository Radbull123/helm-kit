"""Appends one JSON line per unlock or write attempt, and per owner read refused for host, fetch site or session; it never holds the key, a code, the cookie, a token, the proof or the owner's words."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from harness_control_plane.models import FrozenModel
from harness_control_plane.offloop import run_locked

ATTEMPTS_FILE = Path("control-pane") / "attempts.jsonl"
UTC_SECOND = "%Y-%m-%dT%H:%M:%SZ"


class Attempt(FrozenModel):
    at: str
    route: str
    result: str
    kind: str = ""
    id: str = ""
    rec_tag: str = ""
    to: str = ""
    item: str = ""
    commits: list[str] = []


def utc_text(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).strftime(UTC_SECOND)


def nothing_to_apply(written: None) -> None:
    return written


class AttemptLog:
    def __init__(self, state_dir: Path, clock: Callable[[], float]) -> None:
        self.path = state_dir / ATTEMPTS_FILE
        self.clock = clock
        self.lock = asyncio.Lock()

    async def record(self, route: str, result: str, **details: object) -> None:
        await self.append(Attempt(at=utc_text(self.clock()), route=route, result=result, **details))  # type: ignore[arg-type]

    async def append(self, attempt: Attempt) -> None:
        """Written in a worker thread, one line at a time, so the event loop never waits on the disk."""
        await run_locked(self.lock, partial(self.write_line, attempt.model_dump_json()), nothing_to_apply)

    def write_line(self, line: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as log_file:
            log_file.write(line + "\n")
