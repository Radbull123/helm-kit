"""The sub-agent classifier: which model and which effort a piece of work gets."""

import asyncio
from pathlib import Path
from typing import NamedTuple

from claude_agent_sdk import query

from .call import Ask, research, triage
from .resolve import route
from .schema import Research, Task, Verdict

__all__ = ["Classification", "Task", "Verdict", "classify"]


class Classification(NamedTuple):
    verdict: Verdict
    research: Research | None  # what the search found, kept so a verdict can be checked afterwards; None when not run


def classify(task: Task, root: Path | None = None, ask: Ask = query) -> Classification:
    """Triage the brief; when the work needs judgement, search the project before deciding; then route in code."""
    return asyncio.run(_classify(task, root or Path.cwd(), ask))


async def _classify(task: Task, root: Path, ask: Ask) -> Classification:
    triaged = await triage(task, ask)
    found = await research(task, root, ask) if triaged.judgement_needed else None
    return Classification(route(triaged, found, task.risk_zone), found)
