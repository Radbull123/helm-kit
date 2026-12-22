"""What the Stop hook asks of a session that wrote module prose, run as Claude Code runs it, on a memory repository."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from helm_kit.runner import ToolRunner, git_output
from kit.tests.hook_runs import LEAD_AGENT, MEMORY_FOLDER, HookRun, main_agent_fields, run_blocking_hook

MEMORY_STOP_HOOK = "memory_stop.py"
BLOCK_EXIT = 2
NOTE_PATH = "modules/billing/notes.md"
PROGRESS_PATH = "modules/billing/progress.md"
NOTE = "A note\n"
PROGRESS_BLOCK = "## 2026-01-01 · billing · claude-code\n"

over_agents = pytest.mark.parametrize("agent_fields", [{}, main_agent_fields(LEAD_AGENT)], ids=["a plain lead", "the lead agent"])


def stop_after_writing(
    project: Path, environ: dict[str, str], agent_fields: dict[str, str], texts: dict[str, str]
) -> HookRun:
    """The Stop check of a session whose transcript wrote `texts`, each a path under the memory repository."""
    memory = project / MEMORY_FOLDER
    git_output(ToolRunner(environ), memory, "init", "--quiet")
    entries = []
    for relative_path, text in texts.items():
        written = memory / relative_path
        written.write_text(text)
        tool_input = {"file_path": str(written), "content": text}
        call = {"type": "tool_use", "id": relative_path, "name": "Write", "input": tool_input}
        result = {"type": "tool_result", "tool_use_id": relative_path, "content": "written"}
        entries.append({"type": "assistant", "message": {"content": [call]}})
        entries.append({"type": "user", "message": {"content": [result]}})
    transcript = project / "transcript.jsonl"
    transcript.write_text("".join(json.dumps(entry) + "\n" for entry in entries))
    payload = {"session_id": "sess-lead", "transcript_path": str(transcript), "stop_hook_active": False, **agent_fields}
    return run_blocking_hook(project, MEMORY_STOP_HOOK, payload, environ)


# Red when the check asks for nothing, or takes a payload that holds `agent_type` for one it need not check.
@over_agents
def test_stop__when_module_prose_has_no_progress_block__then_the_session_is_not_let_finish(
    hook_project, git_environ, agent_fields
):
    stopped = stop_after_writing(hook_project, git_environ, agent_fields, {NOTE_PATH: NOTE})

    assert stopped.exit_code == BLOCK_EXIT, stopped
    assert PROGRESS_PATH in stopped.errors, stopped


# Red when a new block is not counted, or when a payload that holds `agent_type` ends the check before the commit.
@over_agents
def test_stop__when_module_prose_has_a_new_progress_block__then_the_session_finishes_and_the_prose_is_committed(
    hook_project, git_environ, agent_fields
):
    stopped = stop_after_writing(hook_project, git_environ, agent_fields, {NOTE_PATH: NOTE, PROGRESS_PATH: PROGRESS_BLOCK})

    assert stopped.exit_code == 0, stopped
    memory = hook_project / MEMORY_FOLDER
    committed = git_output(ToolRunner(git_environ), memory, "log", "--all", "--name-only", "--format=")
    assert set(committed.split()) == {NOTE_PATH, PROGRESS_PATH}, stopped
