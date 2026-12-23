"""The one model call: a piece of work in, a model and an effort out.

Which work gets what, and why, stands in `instructions.md`, with worked examples in `examples.md`. Here is only what
must not rest on a model: the shape of its answer, and the floor under work whose mistakes cost most.
"""

import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, Message, ResultError, ResultMessage, query

from .schema import Answer, Task

CLASSIFIER_MODEL = "claude-haiku-5-5"
MAX_TURNS = 15  # the instructions allow eight looks; the rest is for the answer itself
READ_ONLY_TOOLS = ["Grep", "Glob", "Read"]
OPUS_HIGH_ZONES = ("security", "irreversible-data")
CUT_SHORT = Answer(
    why=f"the search was cut short at its cap of {MAX_TURNS} turns, so this is the safe choice and not the model's.",
    model="opus",
    effort="high",
)
# The question stands after the work, which can be very long.
PROMPT = """<work>
{task.task}
</work>
<accepted_when>
{task.acceptance}
</accepted_when>
<risk_zone>{task.risk_zone}</risk_zone>

Which model and which effort does this work need? Do not do the work."""
type Ask = Callable[..., AsyncIterator[Message]]  # the SDK's `query`, or a scripted stand-in in a test


async def classify(task: Task, root: Path, ask: Ask = query) -> Answer:
    """The model's answer, or an exception when it gave none in the shape: a guess would look like an answer."""
    texts = [Path(__file__).with_name(name).read_text(encoding="utf-8") for name in ("instructions.md", "examples.md")]
    options = ClaudeAgentOptions(
        model=CLASSIFIER_MODEL,
        effort="medium",  # Haiku 5.5's own default; at `low` it is more likely to skip a search it needs
        system_prompt="\n\n".join(texts),
        output_format={"type": "json_schema", "schema": Answer.model_json_schema()},
        max_turns=MAX_TURNS,
        cwd=str(root),
        tools=READ_ONLY_TOOLS,
        allowed_tools=READ_ONLY_TOOLS,  # approved without a prompt, since nobody is there to answer one
        setting_sources=[],  # no project settings, hooks or CLAUDE.md from whatever repository this runs in
        skills=[],  # `None` is not "off": the CLI's own defaults would still list skills, and a listing is context
        strict_mcp_config=True,  # and no server from a project .mcp.json, user settings or a plugin either
        settings=json.dumps({"autoMemoryEnabled": False}),  # `setting_sources=[]` leaves the profile's auto memory in
        extra_args={"no-session-persistence": None},  # nothing resumes a call, so its transcript is not kept
    )
    structured_output: object = None
    try:
        async for message in ask(prompt=PROMPT.format(task=task), options=options):
            if isinstance(message, ResultMessage):
                structured_output = message.structured_output
    except ResultError as error:
        if error.subtype != "error_max_turns":
            raise
        return CUT_SHORT
    answer = Answer.model_validate(structured_output)
    if task.risk_zone not in OPUS_HIGH_ZONES:
        return answer
    # Never lowered: `fable` is chosen for work with no precedent, and `xhigh` is above the floor.
    model = "fable" if answer.model == "fable" else "opus"
    effort = "xhigh" if answer.effort == "xhigh" else "high"
    return Answer(why=answer.why, model=model, effort=effort)
