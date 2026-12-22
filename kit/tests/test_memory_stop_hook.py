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
SESSION_ID = "sess-lead"
OWN_BLOCK = f"## 2026-01-01 · billing · claude-code (session {SESSION_ID})\n"
OTHER_BLOCK = "## 2026-01-01 · billing · claude-code (session sess-other)\n"


def committed_paths(project: Path, environ: dict[str, str]) -> set[str]:
    memory = project / MEMORY_FOLDER
    return set(git_output(ToolRunner(environ), memory, "log", "--all", "--name-only", "--format=").split())


over_agents = pytest.mark.parametrize("agent_fields", [{}, main_agent_fields(LEAD_AGENT)], ids=["a plain lead", "the lead agent"])


def stop_after_writing(
    project: Path, environ: dict[str, str], agent_fields: dict[str, str], texts: dict[str, str], by_shell: dict[str, str]
) -> HookRun:
    """The Stop check of a session whose transcript wrote `texts`, each a path under the memory repository. `by_shell`
    reaches its files with no call in the transcript, as a shell's write does."""
    memory = project / MEMORY_FOLDER
    git_output(ToolRunner(environ), memory, "init", "--quiet")
    for relative_path, text in by_shell.items():
        (memory / relative_path).write_text(text)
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
    payload = {"session_id": SESSION_ID, "transcript_path": str(transcript), "stop_hook_active": False, **agent_fields}
    return run_blocking_hook(project, MEMORY_STOP_HOOK, payload, environ)


# Red when the check asks for nothing, or takes a payload that holds `agent_type` for one it need not check.
@over_agents
def test_stop__when_module_prose_has_no_progress_block__then_the_session_is_not_let_finish(
    hook_project, git_environ, agent_fields
):
    stopped = stop_after_writing(hook_project, git_environ, agent_fields, {NOTE_PATH: NOTE}, {})

    assert stopped.exit_code == BLOCK_EXIT, stopped
    assert PROGRESS_PATH in stopped.errors, stopped


# Red when a new block is not counted, or when a payload that holds `agent_type` ends the check before the commit.
@over_agents
def test_stop__when_module_prose_has_a_new_progress_block__then_the_prose_is_committed(
    hook_project, git_environ, agent_fields
):
    texts = {NOTE_PATH: NOTE, PROGRESS_PATH: PROGRESS_BLOCK}
    stopped = stop_after_writing(hook_project, git_environ, agent_fields, texts, {})

    assert stopped.exit_code == 0, stopped
    assert committed_paths(hook_project, git_environ) == {NOTE_PATH, PROGRESS_PATH}, stopped


# Red when the session id in a heading stops counting.
def test_stop__when_a_shell_wrote_the_sessions_own_block__then_the_session_is_let_finish(hook_project, git_environ):
    stopped = stop_after_writing(hook_project, git_environ, {}, {NOTE_PATH: NOTE}, {PROGRESS_PATH: OWN_BLOCK})

    assert stopped.exit_code == 0, stopped


# Red when the block's file is left out of the commit.
def test_stop__when_a_shell_wrote_the_sessions_own_block__then_it_is_committed_with_the_prose(hook_project, git_environ):
    stopped = stop_after_writing(hook_project, git_environ, {}, {NOTE_PATH: NOTE}, {PROGRESS_PATH: OWN_BLOCK})

    assert committed_paths(hook_project, git_environ) == {NOTE_PATH, PROGRESS_PATH}, stopped


# Red when any new block counts, whoever's session its heading names, or the refusal stops naming this session's id.
def test_stop__when_only_another_session_added_a_block__then_the_session_is_not_let_finish(hook_project, git_environ):
    stopped = stop_after_writing(hook_project, git_environ, {}, {NOTE_PATH: NOTE}, {PROGRESS_PATH: OTHER_BLOCK})

    assert stopped.exit_code == BLOCK_EXIT, stopped
    assert f"(session {SESSION_ID})" in stopped.errors, stopped
