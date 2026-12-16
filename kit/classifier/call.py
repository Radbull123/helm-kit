"""The one place a model is asked anything, kept as thin as the design allows.

Everything that can be decided without a model lives in `resolve.py`. This module only gets one structured answer
back, and refuses rather than guesses when it does not come: a guessed verdict would be indistinguishable from a
real one, and the caller would route work on it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, Message, ResultMessage
from pydantic import BaseModel, ValidationError

from .schema import Research, Task, Triage

CLASSIFIER_MODEL = "claude-haiku-5-5"
# Haiku 5.5's own default. At `low` the model is more likely to skip a search or a check, and skipping one is this
# classifier's failure mode. Named here so an eval showing `low` holds is one line to act on.
CLASSIFIER_EFFORT = "medium"
# What every call is told, then what this call is told: one shared base, so the common rules are written once.
INSTRUCTIONS = Path(__file__).parent / "instructions"
BASE = "base.md"
# Enough for a handful of Grep/Glob passes and a Read of what they turn up; a search that needs more has wandered.
RESEARCH_MAX_TURNS = 15
# Read-only on purpose: research proves what exists, so it never needs to change or run anything to do it.
RESEARCH_TOOLS = ["Grep", "Glob", "Read"]
BRIEF = "The work:\n{task}\n\nWhat would make the work accepted:\n{acceptance}"
NO_VERDICT = "{model} gave no usable {what} ({reason}); classify it again, and pick the model by hand if it keeps happening."
type Ask = Callable[..., AsyncIterator[Message]]  # the SDK's `query`, or a scripted stand-in in a test


class AnswerRefused(Exception):
    """The model did not answer, so there is no verdict to be had and none is invented."""


async def triage(task: Task, ask: Ask) -> Triage:
    """Judgement and effort, from the brief alone: no tools, one turn."""
    return await consult(task, "triage.md", Triage, ask)


async def research(task: Task, root: Path, ask: Ask) -> Research:
    """What the project already holds for the work, found by searching `root` read-only."""
    return await consult(task, "research.md", Research, ask, tools=RESEARCH_TOOLS, root=root)


async def consult[Answer: BaseModel](
    task: Task, prompt: str, shape: type[Answer], ask: Ask, tools: list[str] | None = None, root: Path | None = None
) -> Answer:
    """Ask Haiku one prompt about one brief and return its answer in `shape`, or refuse; never a guess."""
    options = ClaudeAgentOptions(
        model=CLASSIFIER_MODEL,
        effort=CLASSIFIER_EFFORT,
        system_prompt="\n\n".join((INSTRUCTIONS / name).read_text(encoding="utf-8") for name in (BASE, prompt)),
        output_format={"type": "json_schema", "schema": shape.model_json_schema()},
        max_turns=RESEARCH_MAX_TURNS if tools else 1,
        cwd=str(root) if root else None,
        tools=tools or [],
        allowed_tools=tools or [],  # approved without a prompt, since nobody is there to answer one
        setting_sources=[],  # no project settings, hooks or CLAUDE.md from whatever repository this runs in
        skills=[],  # `None` is not "off": the CLI's own defaults would still list skills, and a listing is context
        strict_mcp_config=True,  # and no server from a project .mcp.json, user settings or a plugin either
    )
    what = shape.__name__.lower()
    result: ResultMessage | None = None
    try:
        async for message in ask(prompt=BRIEF.format(task=task.task, acceptance=task.acceptance), options=options):
            if isinstance(message, ResultMessage):
                result = message
    except Exception as error:
        raise AnswerRefused(NO_VERDICT.format(model=CLASSIFIER_MODEL, what=what, reason=f"{type(error).__name__}: {error}")) from error
    if result is None or result.is_error or result.structured_output is None:
        reason = "no result" if result is None else f"the call ended with {result.subtype}"
        raise AnswerRefused(NO_VERDICT.format(model=CLASSIFIER_MODEL, what=what, reason=reason))
    try:
        return shape.model_validate(result.structured_output)
    except ValidationError as error:
        raise AnswerRefused(NO_VERDICT.format(model=CLASSIFIER_MODEL, what=what, reason=f"wrong shape: {error}")) from error
