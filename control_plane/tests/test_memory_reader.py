"""The memory reader keeps its blocking file and git reads off the event loop: entered through its Loader seam, which only
stands for memory here because real-memory reads are proven through HTTP in test_memory_api.py and test_record_api.py."""

from __future__ import annotations

import asyncio
import threading

from control_plane.tests.control_plane_runs import NEVER_DUE_SECONDS, PUBLIC_PORT
from control_plane.tests.loop_runs import in_own_loop
from harness_control_plane.memory.reader import CachedIndexReader
from harness_control_plane.models import FrozenModel
from harness_control_plane.services.memory_port import MemoryIndex
from harness_control_plane.settings import IdVocabulary, WebSettings

GATE_SECONDS = 5.0  # the most a gated read waits; reached only when the read held the loop


class GatedLoader:
    """A memory whose second read waits for a gate that only a coroutine running beside the read can open."""

    def __init__(self, vocabulary: IdVocabulary) -> None:
        self.vocabulary = vocabulary
        self.reads = 0
        self.started = threading.Event()
        self.gate = threading.Event()
        self.let_through: bool | None = None

    def fingerprint(self) -> object:
        return self.reads

    def load(self, full: bool = False) -> MemoryIndex:
        self.reads += 1
        if self.reads > 1:
            self.started.set()
            self.let_through = self.gate.wait(GATE_SECONDS)
        return MemoryIndex(records={}, relations={}, answers={}, prs={}, modules=[f"read {self.reads}"], vocabulary=self.vocabulary,
                           acceptance={})


class GatedRead(FrozenModel):
    let_through: bool | None
    modules: list[str]


def test_reader__when_memory_is_read_again__then_the_event_loop_keeps_running_other_work(memory_project):
    settings = WebSettings(project=memory_project, port=PUBLIC_PORT, refresh_seconds=NEVER_DUE_SECONDS)
    loader = GatedLoader(IdVocabulary.from_settings(settings))

    async def scenario() -> GatedRead:
        reader = await CachedIndexReader.open(settings, loader=loader)
        refreshing = asyncio.create_task(reader.refresh())
        await asyncio.to_thread(loader.started.wait, GATE_SECONDS)
        loader.gate.set()  # this coroutine runs here only if the read left the loop free
        await refreshing
        return GatedRead(let_through=loader.let_through, modules=(await reader.current()).modules)

    assert in_own_loop(scenario()) == GatedRead(let_through=True, modules=["read 2"])
