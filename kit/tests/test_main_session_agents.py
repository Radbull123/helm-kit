"""A session started with `claude --agent` on one of the plugin's two main-session agents, or on helm:researcher, run
on the real `claude` that claude-agent-sdk bundles. Nothing is paid: the recording hook refuses the prompt, the API
address is a closed local port and the key is a dummy."""

from __future__ import annotations

import json
import os
import shlex
from pathlib import Path

import claude_agent_sdk
import pytest
from pydantic import BaseModel

from helm_kit.runner import ToolRunner
from kit.tests.helm_kit_runs import REPOSITORY_ROOT
from kit.tests.hook_runs import HELM_AGENT, LEAD_AGENT, main_agent_fields

BUNDLED_CLAUDE = Path(claude_agent_sdk.__file__).parent / "_bundled" / "claude"
CLOSED_ADDRESS = "http://127.0.0.1:9"
DUMMY_KEY = "sk-ant-not-a-key"
# Not the agents' model, so a session that reports theirs took it from the agent file and not from the settings.
SETTINGS_MODEL = "sonnet"
# The exit code with which a UserPromptSubmit hook refuses the prompt, so no request is ever built.
REFUSE_PROMPT_EXIT = 2
RECORDED_EVENTS = {"SessionStart": 0, "UserPromptSubmit": REFUSE_PROMPT_EXIT}
# What both agents withhold, and three tools a lead's loop and dispatch cannot work without.
WITHHELD_TOOLS = {"CronCreate", "CronDelete", "CronList", "NotebookEdit"}
NEEDED_TOOLS = {"Skill", "ScheduleWakeup", "SendMessage"}
AGENT_SKILLS = {LEAD_AGENT: {"helm:team-start", "helm:ask-desk"}, HELM_AGENT: {"helm:helm-ritual"}}
# Helm's research sub-agent, started here as a session, where its tool list binds the same way.
RESEARCHER_AGENT = "helm:researcher"
WEB_TOOLS = {"WebSearch", "WebFetch"}
# What would let it run or write something, itself, through an agent of its own or through a skill's inline `!` command.
RUNNING_AND_WRITING_TOOLS = {"Bash", "Write", "Edit", "NotebookEdit", "Agent", "Task", "Skill"}


class AgentSession(BaseModel):
    agent: str
    hook_inputs: dict[str, dict]
    init: dict


def recording_settings(folder: Path) -> Path:
    hooks = {
        event: [{"hooks": [{"type": "command", "command": f"cat > {shlex.quote(str(folder / event))}; exit {code}"}]}]
        for event, code in RECORDED_EVENTS.items()
    }
    settings = folder / "settings.json"
    settings.write_text(json.dumps({"model": SETTINGS_MODEL, "hooks": hooks}))
    return settings


def start_session(folder: Path, agent: str) -> AgentSession:
    """One `claude -p` run as `agent`, the plugin loaded from this repository, in a home that holds nothing."""
    environ = {
        "PATH": os.environ["PATH"],
        "HOME": str(folder),
        "CLAUDE_CONFIG_DIR": str(folder / "config"),
        "ANTHROPIC_API_KEY": DUMMY_KEY,
        "ANTHROPIC_BASE_URL": CLOSED_ADDRESS,
        "CLAUDE_CODE_MAX_RETRIES": "0",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }
    command = [
        BUNDLED_CLAUDE, "-p", "hello", "--agent", agent, "--plugin-dir", REPOSITORY_ROOT,
        "--settings", recording_settings(folder), "--output-format", "stream-json", "--verbose",
    ]
    finished = ToolRunner(environ).run(command, cwd=folder, stdin_text="")
    messages = [json.loads(line) for line in finished.stdout.splitlines() if line.startswith("{")]
    init = next((message for message in messages if message.get("subtype") == "init"), None)
    assert init is not None, f"claude did not start a session as {agent}: {finished.detail}"
    hook_inputs = {event: json.loads((folder / event).read_text()) for event in RECORDED_EVENTS}
    return AgentSession(agent=agent, hook_inputs=hook_inputs, init=init)


@pytest.fixture(scope="module", params=list(AGENT_SKILLS), ids=["lead", "Helm"])
def agent_session(request, tmp_path_factory) -> AgentSession:
    return start_session(tmp_path_factory.mktemp("agent-session"), request.param)


# Red when a later `claude` sends `agent_id` for a main-thread agent, or stops naming the agent in a hook's input.
def test_agent_session__when_it_starts__then_hooks_see_a_main_thread_named_for_the_agent(agent_session):
    for event, hook_input in agent_session.hook_inputs.items():
        about_agents = {key: value for key, value in hook_input.items() if key.startswith("agent")}
        assert about_agents == main_agent_fields(agent_session.agent), event


# Red when an agent file loses its `model` line or its withheld tools. The last assertion checks that the plugin still
# ships those skills.
def test_agent_session__when_it_starts__then_it_is_set_up_as_its_agent_file_says(agent_session):
    assert agent_session.init["model"].startswith("claude-opus")
    tools = set(agent_session.init["tools"])
    assert not tools & WITHHELD_TOOLS
    assert NEEDED_TOOLS <= tools
    assert AGENT_SKILLS[agent_session.agent] <= set(agent_session.init["skills"])


# Red when a tool that runs or writes joins the researcher's list, or a web tool leaves it.
def test_researcher__when_it_starts__then_it_holds_the_web_tools_without_a_way_to_run_or_write(tmp_path):
    tools = set(start_session(tmp_path, RESEARCHER_AGENT).init["tools"])

    assert WEB_TOOLS <= tools
    assert not tools & RUNNING_AND_WRITING_TOOLS
