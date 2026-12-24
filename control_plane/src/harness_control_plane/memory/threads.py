"""A record's history, and whose turn each record is, are worked out by harness_core: this module only asks it, one read at a time,
and scrubs the answer; any failure becomes one the server can answer."""

from __future__ import annotations

import asyncio
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import Self

from harness_control_plane.memory.checklist import same
from harness_control_plane.memory.redact import scrub_value
from harness_control_plane.offloop import run_locked
from harness_control_plane.services.memory_port import ThreadPage

PAGE_SIZE = 20  # the number the page's checklist item names


class HarnessThreads:
    """Answers ThreadReader by asking harness_core.harness."""

    def __init__(self, rule: ModuleType, memory_root: Path) -> None:
        self.rule = rule
        self.memory_root = memory_root
        self.lock = asyncio.Lock()

    @classmethod
    def load(cls, memory_root: Path) -> Self:
        import harness_core.harness as rule  # it reads the project file, so it is imported at start, never with main
        return cls(rule, memory_root)

    async def page(self, record_id: str, before: str | None) -> ThreadPage:
        return await run_locked(self.lock, partial(self.read_page, record_id, before), same)

    def read_page(self, record_id: str, before: str | None) -> ThreadPage:
        try:
            memory = self.rule.Memory(self.memory_root)
            return ThreadPage.model_validate(scrub_value(self.rule.thread_page(memory, record_id, before=before, limit=PAGE_SIZE)))
        except (Exception, SystemExit) as error:
            # A SystemExit would end the event loop, and a message may quote memory: only the type leaves this thread.
            raise RuntimeError(type(error).__name__) from None
