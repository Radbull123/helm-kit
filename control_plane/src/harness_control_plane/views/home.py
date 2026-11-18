"""The home view: each module's task counts by status and open questions, and the newest decisions."""

from __future__ import annotations

from harness_control_plane.models import FrozenModel
from harness_control_plane.snapshot import Snapshot
from harness_control_plane.views.board import COLUMNS
from harness_control_plane.views.repository import RecordRepository, newest_first
from harness_control_plane.views.summary import Summary, summary_of

NEWEST_DECISIONS_ON_HOME = 8


class ModuleCounts(FrozenModel):
    module: str
    counts: dict[str, int]
    open_questions: int


class HomeView(FrozenModel):
    modules: list[ModuleCounts]
    columns: list[str]
    newest_decisions: list[Summary]


def home_view(snapshot: Snapshot) -> HomeView:
    repository = RecordRepository(snapshot.index)
    per_module = []
    for module in repository.modules:
        module_tasks = repository.tasks_of(module)
        counts = {status: sum(1 for task in module_tasks if task.status == status) for status, _ in COLUMNS}
        per_module.append(ModuleCounts(module=module, counts=counts, open_questions=len(repository.open_questions(module))))
    decisions = newest_first(repository.of_kind("decision"))[:NEWEST_DECISIONS_ON_HOME]
    return HomeView(modules=per_module, columns=[label for _, label in COLUMNS], newest_decisions=[summary_of(decision) for decision in decisions])
