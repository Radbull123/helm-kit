"""What the tests of off-loop work share: a coroutine run on a fresh event loop in a thread of its own, and a wait on a condition
that hands the loop to every other task between looks."""

from __future__ import annotations

import asyncio
import os
import shutil
from collections.abc import Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from control_plane.tests.control_plane_runs import TEST_OWNER_KEY
from harness_control_plane.owner.keys import OwnerKey
from harness_control_plane.owner.runner import CliRunner

POLL_SECONDS = 0.01
SLOW_CLI = Path(__file__).with_name("slow_cli.py")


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


class SlowCli:
    """The stand-in, laid out as a harness copy's bin/harness.py, and the files it and its test pass between them."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.bin = root / "bin"
        self.bin.mkdir(parents=True)
        shutil.copyfile(SLOW_CLI, self.bin / "harness.py")
        self.memory = root / "memory"
        self.memory.mkdir()

    def runner(self, timeout_seconds: float) -> CliRunner:
        owner_key = OwnerKey.from_text(TEST_OWNER_KEY)
        assert owner_key is not None
        return CliRunner(owner_key, self.memory, harness_py=self.bin / "harness.py", timeout_seconds=timeout_seconds)

    def with_grandchild(self) -> None:
        (self.bin / "grandchild").touch()

    def release(self) -> None:
        (self.bin / "release").touch()

    def pid(self) -> int | None:
        return self.number_in("pid")

    def grandchild_pids(self) -> list[int]:
        return [int(written.read_text()) for written in self.bin.glob("grandchild.*.pid")]

    def is_done(self) -> bool:
        return (self.bin / "done").exists()

    def number_in(self, name: str) -> int | None:
        written = self.bin / name
        return int(written.read_text()) if written.exists() else None


def is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
