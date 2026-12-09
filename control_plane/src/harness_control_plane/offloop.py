"""Blocking file work runs in a worker thread and its result is applied on the event loop, under one asyncio.Lock that a
cancelled caller leaves held until the thread returns, so two runs never overlap."""

import asyncio
from collections.abc import Callable


async def run_locked[T, R](lock: asyncio.Lock, work: Callable[[], T], apply: Callable[[T], R]) -> R:
    await lock.acquire()
    running = asyncio.ensure_future(asyncio.to_thread(work))

    def release_after(done: asyncio.Future[T]) -> None:
        if not done.cancelled():
            done.exception()  # retrieved, so a dropped failure logs no "exception was never retrieved"
        lock.release()

    try:
        result = await asyncio.shield(running)
    except asyncio.CancelledError:
        running.add_done_callback(release_after)  # the thread still runs: release when it returns, drop its result
        raise
    except BaseException:
        lock.release()
        raise
    try:
        return apply(result)  # on the loop thread, still under the lock
    finally:
        lock.release()
