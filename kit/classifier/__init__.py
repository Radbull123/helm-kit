"""The sub-agent classifier: which model and which effort a piece of work gets."""

import asyncio
from pathlib import Path
from typing import NamedTuple

from .call import research, triage
from .resolve import route
from .schema import Research, Task, Verdict

__all__ = ["Classification", "Task", "Verdict", "classify"]


class Classification(NamedTuple):
    verdict: Verdict
    research: Research | None  # what the search found, kept so a verdict can be checked afterwards; None when not run


def classify(task: Task, root: Path | None = None) -> Classification:
    """Triage the brief; when the work needs judgement, search the project before deciding; then route in code."""
    return asyncio.run(_classify(task, root or Path.cwd()))


async def _classify(task: Task, root: Path) -> Classification:
    triaged = await triage(task)
    found = await research(task, root) if triaged.judgement_needed else None
    return Classification(route(triaged, found, task.risk_zone), found)
