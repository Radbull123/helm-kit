"""A digest day is harness_core's own view of it, so this module only asks for it, one read at a time, and names the days of the
list. No digest rule is kept here."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

from harness_control_plane.memory.checklist import same
from harness_control_plane.memory.digests import digest_files
from harness_control_plane.offloop import run_locked
from harness_control_plane.services.digest_port import DigestListed, DigestUnreadable

if TYPE_CHECKING:
    from harness_core.harness import Memory

# The latest calendar date anywhere: the container runs on UTC, and Helm dates a digest on the owner's own clock.
LATEST_TIME_ZONE = timezone(timedelta(hours=14))

logger = logging.getLogger(__name__)


class HarnessDigests:
    """Answers DigestReader by asking harness_core, one read at a time."""

    def __init__(self, rule: ModuleType, memory_root: Path, clock: Callable[[], float] = time.time) -> None:
        self.rule = rule
        self.memory_root = memory_root
        self.clock = clock
        self.lock = asyncio.Lock()

    async def days(self) -> list[DigestListed]:
        return await run_locked(self.lock, self.listed_days, same)

    async def day(self, raw_day: str) -> dict[str, Any] | None:
        return await run_locked(self.lock, partial(self.held_day, raw_day), same)

    @contextmanager
    def reading(self, unreadable: str) -> Iterator[Memory]:
        """harness refuses by SystemExit as well as by an error; either becomes the sentence that names what to run."""
        try:
            yield self.rule.Memory(self.memory_root)
        except (Exception, SystemExit) as error:
            # The error's type alone, never its message, which may quote memory.
            logger.warning("harness stopped with %s: %s", type(error).__name__, unreadable)
            raise DigestUnreadable(unreadable) from error

    def listed_days(self) -> list[DigestListed]:
        with self.reading("harness cannot read the digests; run harness doctor to see why") as memory:
            # Imported inside the read, here and below: it loads harness.py, which reads the project file, so importing the app must not.
            from harness_core.digest_day import digest_waits

            entries = list(digest_waits(memory))
        return [DigestListed(day=entry.day.isoformat(), label=f"{entry.day:%a} {entry.day.day} {entry.day:%b}", waits=entry.waits)
                for entry in sorted(entries, key=lambda counted: counted.day, reverse=True)]

    def held_day(self, raw_day: str) -> dict[str, Any] | None:
        """The request's text is only compared with the names of the digest files, never joined to a path."""
        if raw_day not in dict(digest_files(self.memory_root)):
            return None
        day = date.fromisoformat(raw_day)
        if day > datetime.fromtimestamp(self.clock(), LATEST_TIME_ZONE).date():
            return None
        with self.reading(f"harness cannot read the digest of {raw_day}; run harness digest show --date {raw_day} to see why") as memory:
            from harness_core.digest_day import digest_day_view

            view = digest_day_view(memory, day)
        return view.model_dump(mode="json")
