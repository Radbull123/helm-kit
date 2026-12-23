"""The sub-agent classifier: which model and which effort a piece of work gets."""

import asyncio
from pathlib import Path

from claude_agent_sdk import query
from pydantic import BaseModel, ConfigDict

from hooks.project_settings import find_project_file, settings_from_file

from .call import Ask, TurnCapReached, research, triage
from .resolve import route
from .schema import Research, Task, Verdict

__all__ = ["Classification", "Task", "Verdict", "classify"]


class Classification(BaseModel):
    model_config = ConfigDict(frozen=True)

    verdict: Verdict
    research: Research | None  # what the search found, to check a verdict afterwards; None if not run or cut short
    cut_short: bool  # the search stopped at its turn cap, so the verdict rests on the triage and the zone floor alone


def classify(task: Task, root: Path | None = None, ask: Ask = query) -> Classification:
    """Triage the brief; when the work needs judgement, search the project before deciding; then route in code."""
    root, home = root or Path.cwd(), Path.home()
    project_file = find_project_file(str(root), home)
    if project_file:  # without one, the caller's profile stays
        settings_from_file(project_file, home).use_first_profile(home)
    return asyncio.run(_classify(task, root, ask))


async def _classify(task: Task, root: Path, ask: Ask) -> Classification:
    triaged = await triage(task, ask)
    found = None
    cut_short = False
    if triaged.judgement_needed:
        try:
            found = await research(task, root, ask)
        except TurnCapReached:
            cut_short = True
    return Classification(verdict=route(triaged, found, task.risk_zone), research=found, cut_short=cut_short)
