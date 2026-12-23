"""The one place a model is asked anything, kept as thin as the design allows.

Everything that can be decided without a model lives in `resolve.py`. This module only gets one structured answer
back, and refuses rather than guesses when it does not come: a guessed verdict would be indistinguishable from a
real one, and the caller would route work on it. The one exception is a search cut at its turn cap, which
`__init__.py` lets go on without its answer.
"""

from __future__ import annotations

import json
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
# `setting_sources=[]` leaves the profile's auto memory of the project in every prompt; this setting takes it out.
NO_AUTO_MEMORY = json.dumps({"autoMemoryEnabled": False})
BRIEF = "The work:\n{task}\n\nWhat would make the work accepted:\n{acceptance}"
NO_VERDICT = "{model} gave no usable {what} ({reason}); classify it again, and pick the model by hand if it keeps happening."
# What the SDK reports as a result's `subtype` when a call stops at `max_turns`; it exports no constant for it.
TURN_CAP = "error_max_turns"
type Ask = Callable[..., AsyncIterator[Message]]  # the SDK's `query`, or a scripted stand-in in a test


class AnswerRefused(Exception):
    """The model did not answer, so there is no verdict to be had and none is invented."""


class TurnCapReached(AnswerRefused):
    """The call stopped at its turn cap before it answered; only the search may go on without its answer."""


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
        settings=NO_AUTO_MEMORY,
        extra_args={"no-session-persistence": None},  # nothing resumes a call, so its transcript is not kept
    )
    what = shape.__name__.lower()
    result: ResultMessage | None = None
    failure: Exception | None = None
    try:
        async for message in ask(prompt=BRIEF.format(task=task.task, acceptance=task.acceptance), options=options):
            if isinstance(message, ResultMessage):
                result = message
    except Exception as error:
        failure = error
    # The SDK yields the error result before it raises, so the result tells a turn cap from every other failure.
    if result is not None and result.subtype == TURN_CAP:
        raise TurnCapReached(NO_VERDICT.format(model=CLASSIFIER_MODEL, what=what, reason=f"the call ended with {result.subtype}")) from failure
    if failure is not None:
        raise AnswerRefused(NO_VERDICT.format(model=CLASSIFIER_MODEL, what=what, reason=f"{type(failure).__name__}: {failure}")) from failure
    if result is None or result.is_error or result.structured_output is None:
        reason = "no result" if result is None else f"the call ended with {result.subtype}"
        raise AnswerRefused(NO_VERDICT.format(model=CLASSIFIER_MODEL, what=what, reason=reason))
    try:
        return shape.model_validate(result.structured_output)
    except ValidationError as error:
        raise AnswerRefused(NO_VERDICT.format(model=CLASSIFIER_MODEL, what=what, reason=f"wrong shape: {error}")) from error
