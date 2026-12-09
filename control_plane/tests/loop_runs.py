"""What the tests of off-loop work share: a coroutine run on a fresh event loop in a thread of its own, and a wait on a condition
that hands the loop to every other task between looks."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from typing import Any

POLL_SECONDS = 0.01


def in_own_loop[Result](work: Coroutine[Any, Any, Result]) -> Result:
    """A browser test earlier in the run can leave an event loop running in this thread, where asyncio.run would refuse."""
    with ThreadPoolExecutor(max_workers=1) as thread:
        return thread.submit(asyncio.run, work).result()


async def eventually(condition: Callable[[], bool], timeout: float, what: str) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not condition():
        if loop.time() > deadline:
            raise AssertionError(f"{what} did not happen within {timeout} s")
        await asyncio.sleep(POLL_SECONDS)
