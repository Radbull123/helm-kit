"""run_locked: blocking work in a worker thread, its result applied on the event loop, one at a time under one lock."""

from __future__ import annotations

import asyncio
import threading

import pytest

from control_plane.tests.loop_runs import eventually, in_own_loop
from harness_control_plane.models import FrozenModel
from harness_control_plane.offloop import run_locked

WORK_SECONDS = 5.0  # the most the worker waits to be let go; reached only when the test fails
NEXT_RUN_SECONDS = 5.0  # the most the next run waits for the lock; reached only when the test fails


class CancelledRun(FrozenModel):
    held_while_working: bool
    applied: list[str]


class FailedRun(FrozenModel):
    error: str
    applied: list[str]


class WorkFailed(Exception):
    """What the test's work raises, as a disk write that fails would."""


def test_run_locked__when_its_caller_is_cancelled__then_the_lock_stays_held_until_the_work_returns_and_nothing_is_applied():
    async def scenario() -> CancelledRun:
        lock, started, let_go, applied = asyncio.Lock(), threading.Event(), threading.Event(), []

        def work() -> str:
            started.set()
            let_go.wait(WORK_SECONDS)
            return "read"

        caller = asyncio.create_task(run_locked(lock, work, applied.append))
        await asyncio.to_thread(started.wait, WORK_SECONDS)
        caller.cancel()
        with pytest.raises(asyncio.CancelledError):
            await caller
        held_while_working = lock.locked()
        let_go.set()
        await eventually(lambda: not lock.locked(), WORK_SECONDS, "the lock released once the work returned")
        return CancelledRun(held_while_working=held_while_working, applied=applied)

    assert in_own_loop(scenario()) == CancelledRun(held_while_working=True, applied=[])


def test_run_locked__when_its_work_raises__then_the_next_run_still_gets_the_lock():
    async def scenario() -> FailedRun:
        lock, applied = asyncio.Lock(), []

        def failing_work() -> str:
            raise WorkFailed("disk full")

        with pytest.raises(WorkFailed) as failure:
            await run_locked(lock, failing_work, applied.append)
        await asyncio.wait_for(run_locked(lock, lambda: "read", applied.append), NEXT_RUN_SECONDS)
        return FailedRun(error=str(failure.value), applied=applied)

    assert in_own_loop(scenario()) == FailedRun(error="disk full", applied=["read"])
