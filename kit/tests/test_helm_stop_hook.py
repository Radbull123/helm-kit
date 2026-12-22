"""What the Stop check asks of Helm's main thread for the decisions it wrote, run as Claude Code runs it, on a memory
written through the real CLI."""

from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import NamedTuple

import pytest

from kit.tests.escalation_runs import MODULE, OWNER, laid_out_project, run_project_script
from kit.tests.hook_runs import (
    DEFAULT_STATE_FOLDER,
    HELM_AGENT,
    HELM_SESSION_ID,
    ROLE_FILE_NAME,
    HookRun,
    main_agent_fields,
    run_blocking_hook,
)

HARNESS = "harness.py"
STOP_HOOK = "helm_stop.py"
BLOCK_EXIT = 2
FIRST_QUESTION = f"Q-{MODULE}-0001"
SECOND_QUESTION = f"Q-{MODULE}-0002"
ASK_FLAGS = ["--priority", "P1", "--category", "product", "--why", "the team cannot pick", "--bottom-line", "The team cannot pick a format."]


class Correction(NamedTuple):
    replaced: str
    successor: str


class HelmSession:
    """Helm's main thread in a laid-out project: every `harness decide` it runs lands in its transcript as Claude Code
    writes it, so the Stop check reads the ids the CLI really printed."""

    def __init__(self, tmp_path: Path, environ: dict[str, str]) -> None:
        self.project = laid_out_project(tmp_path, environ)
        self.environ = environ
        self.entries: list[dict] = []
        role_file = self.project / DEFAULT_STATE_FOLDER / ROLE_FILE_NAME
        role_file.parent.mkdir(parents=True, exist_ok=True)
        role_file.write_text(HELM_SESSION_ID + "\n")

    def harness(self, *arguments: str) -> str:
        ran = run_project_script(self.project, self.environ, HARNESS, list(arguments))
        assert ran.exit_code == 0, ran
        return ran.stdout

    def ask(self, question: str) -> None:
        self.harness("ask", MODULE, "--question", question, *ASK_FLAGS)

    def decide(self, question_id: str, *correction: str) -> str:
        arguments = [
            "decide", MODULE, "--decided-by", OWNER, "--category", "product", "--question", question_id,
            "--statement", "CSV ships first.", "--why", "the owner answered", "--bottom-line", "CSV ships first.", *correction,
        ]
        printed = self.harness(*arguments)
        call_id = f"call-{len(self.entries)}"
        command = shlex.join(["harness", *arguments])
        call = {"type": "tool_use", "id": call_id, "name": "Bash", "input": {"command": command}}
        result = {"type": "tool_result", "tool_use_id": call_id, "content": printed}
        self.entries.append({"type": "assistant", "message": {"content": [call]}})
        self.entries.append({"type": "user", "message": {"content": [result]}})
        return printed.strip()

    def stop(self, **fields: str) -> HookRun:
        transcript = self.project / "transcript.jsonl"
        transcript.write_text("".join(json.dumps(entry) + "\n" for entry in self.entries))
        payload = {"session_id": HELM_SESSION_ID, "transcript_path": str(transcript), "stop_hook_active": False, **fields}
        return run_blocking_hook(self.project, STOP_HOOK, payload, self.environ)


def corrected_decision(session: HelmSession, correction_flag: str) -> Correction:
    session.ask("Which export format ships first?")
    replaced = session.decide(FIRST_QUESTION)
    return Correction(replaced, session.decide(FIRST_QUESTION, correction_flag, replaced))


# Red when the check reads only `decision` (it asks for the replaced decision) or only `replaces` (it asks for the
# successor).
@pytest.mark.parametrize("correction_flag", ["--supersedes", "--revokes"], ids=["superseded", "revoked"])
def test_stop__when_a_decision_written_this_session_was_then_corrected__then_no_outbox_file_is_asked_for(
    tmp_path, git_environ, correction_flag
):
    session = HelmSession(tmp_path, git_environ)
    corrected_decision(session, correction_flag)

    stopped = session.stop()

    # A crashed check prints a systemMessage on stdout and exits 0, so a clean allow is checked on both streams.
    assert stopped == HookRun(0, "", ""), stopped


# Red when any corrected note in the outbox excuses every decision, when the check asks for nothing, or when it takes
# a payload that holds `agent_type` for a sub-agent's (the `Helm agent` case).
@pytest.mark.parametrize("agent_fields", [{}, main_agent_fields(HELM_AGENT)], ids=["plain Helm", "Helm agent"])
def test_stop__when_an_active_decision_answering_a_question_has_no_note__then_the_stop_is_blocked_naming_it(
    tmp_path, git_environ, agent_fields
):
    session = HelmSession(tmp_path, git_environ)
    correction = corrected_decision(session, "--supersedes")
    session.ask("Which export format ships second?")
    unanswered = session.decide(SECOND_QUESTION)

    stopped = session.stop(**agent_fields)

    assert stopped.exit_code == BLOCK_EXIT, stopped
    assert f"harness answer {SECOND_QUESTION} --decision {unanswered}" in stopped.errors, stopped
    assert correction.replaced not in stopped.errors, stopped
    assert correction.successor not in stopped.errors, stopped
