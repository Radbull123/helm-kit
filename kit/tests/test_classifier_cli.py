"""The classifier command, entered by its own door with the model's answers scripted.

The model call is the one thing replaced: `ask` plays what the Agent SDK really delivers, so what the command does
with each ending, down to its exit code, stdout and stderr, is seen without a paid call. The live evals are the test
that crosses the real boundary.
"""

import io
import json
import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from claude_agent_sdk import ClaudeAgentOptions, Message, ResultError, ResultMessage
from pydantic import BaseModel, ConfigDict

from kit.classifier.call import RESEARCH_MAX_TURNS
from kit.classifier.cli import EXIT_FAILED, EXIT_OK, EXIT_REFUSED, main
from kit.tests.hook_runs import project_layout

TRIAGE_NEEDS_JUDGEMENT = {"judgement_needed": True, "effort": "medium"}
Call = list[Message | Exception]  # what one model call delivers, in order: messages are yielded, an exception is raised


class Ran(BaseModel):
    model_config = ConfigDict(frozen=True)

    exit_code: int
    stdout: str
    stderr: str
    profiles: list[str | None]  # the CLAUDE_CONFIG_DIR each model call would inherit
    settings: list[str | None]  # what each model call sets over the profile's own settings
    extra_args: list[dict[str, str | None]]  # and the flags it gives the CLI beside them


class ScriptedAsk:
    """Stands in for the SDK's `query`: one script per call, in order, and a call nobody planned fails the test."""

    def __init__(self, calls: list[Call]) -> None:
        self.unplayed = list(calls)
        self.profiles: list[str | None] = []
        self.options: list[ClaudeAgentOptions] = []

    def __call__(self, *, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        if not self.unplayed:
            pytest.fail("the classifier made a model call the test did not script")
        self.profiles.append(os.environ.get("CLAUDE_CONFIG_DIR"))
        self.options.append(options)
        return self._play(self.unplayed.pop(0))

    async def _play(self, call: Call) -> AsyncIterator[Message]:
        for event in call:
            if isinstance(event, Exception):
                raise event
            yield event


def answered(structured_output: object) -> Call:
    return [result("success", structured_output=structured_output)]


def ended_with(subtype: str, reason: str) -> Call:
    """A failed run as the SDK delivers it: the error result is yielded, then `ResultError` is raised from it."""
    error = ResultError(
        f"Claude Code returned an error result: {reason}", data={"subtype": subtype, "errors": [reason]}, exit_code=1
    )
    return [result(subtype, errors=[reason], is_error=True), error]


def result(subtype: str, is_error: bool = False, **fields: object) -> ResultMessage:
    return ResultMessage(
        subtype=subtype, duration_ms=1, duration_api_ms=1, is_error=is_error, num_turns=1, session_id="scripted", **fields
    )


def run_classifier(root: Path, zone: str, calls: list[Call]) -> Ran:
    task = {"task": "review the signature guard", "risk_zone": zone, "acceptance": "an unsigned call is refused"}
    stdout, stderr = io.StringIO(), io.StringIO()
    ask = ScriptedAsk(calls)
    exit_code = main(["--root", str(root)], io.StringIO(json.dumps(task)), stdout, stderr, ask=ask)
    assert not ask.unplayed, "the classifier stopped before it used every scripted call"
    return Ran(
        exit_code=exit_code, stdout=stdout.getvalue(), stderr=stderr.getvalue(), profiles=ask.profiles,
        settings=[options.settings for options in ask.options], extra_args=[options.extra_args for options in ask.options],
    )


@pytest.mark.parametrize(
    ("zone", "expected_verdict"),
    [("security", {"model": "opus", "effort": "high"}), ("none", {"model": "haiku", "effort": "medium"})],
    ids=["a zone with a floor", "a zone with no floor"],
)
def test_classifier__when_the_search_stops_at_its_turn_cap__then_the_triage_and_the_zone_floor_give_the_verdict(
    tmp_path, zone, expected_verdict
):
    cut_short = ended_with("error_max_turns", f"Reached maximum number of turns ({RESEARCH_MAX_TURNS})")

    ran = run_classifier(tmp_path, zone, [answered(TRIAGE_NEEDS_JUDGEMENT), cut_short])

    assert ran.exit_code == EXIT_OK
    assert json.loads(ran.stdout) == expected_verdict
    [line] = ran.stderr.splitlines()
    root = str(tmp_path.resolve())
    assert root in line and "cut short" in line
    assert str(RESEARCH_MAX_TURNS) in line.replace(root, "")  # digits in the temp folder's name must not satisfy it


@pytest.mark.parametrize(
    ("calls", "named_call"),
    [
        ([ended_with("error_max_turns", "Reached maximum number of turns (1)")], "triage"),
        (
            [
                answered(TRIAGE_NEEDS_JUDGEMENT),
                ended_with("error_max_structured_output_retries", "Failed to provide valid structured output"),
            ],
            "research",
        ),
        ([answered(TRIAGE_NEEDS_JUDGEMENT), answered({"precedent": "answer"})], "research"),
    ],
    ids=["the triage stops at its own cap", "the CLI gives up on its structured output", "the answer lacks fields"],
)
def test_classifier__when_a_call_ends_without_an_answer_for_any_other_reason__then_no_verdict(
    tmp_path, calls, named_call
):
    ran = run_classifier(tmp_path, "security", calls)

    assert ran.exit_code == EXIT_FAILED
    assert ran.stdout == ""
    assert f"no usable {named_call}" in ran.stderr


@pytest.mark.parametrize(
    ("profiles", "expected"),
    [(["~/.claude-work", "~/.claude"], "{home}/.claude-work"), (["~/.claude", "~/.claude-work"], None), (None, "{home}/.claude-caller")],
    ids=["another folder", "the default folder, left unnamed", "no project file, the caller's own"],
)
def test_classifier__when_the_caller_is_on_another_profile__then_every_model_call_runs_on_the_projects_first(
    tmp_path, monkeypatch, profiles, expected
):
    home, project = tmp_path / "home", tmp_path / "shop"
    # A login is filed under the profile's path as written, so a folder that is a link must be passed on unresolved.
    (home / "kept-elsewhere").mkdir(parents=True)
    (home / ".claude-work").symlink_to(home / "kept-elsewhere")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude-caller"))
    if profiles:
        project_layout(project, profiles=profiles)
    worktree = project / "worktrees" / "signature-guard"
    worktree.mkdir(parents=True)
    found = {"precedent": "nothing", "findings": [], "searches": ["signature"]}

    ran = run_classifier(worktree, "security", [answered(TRIAGE_NEEDS_JUDGEMENT), answered(found)])

    assert ran.exit_code == EXIT_OK, ran.stderr
    assert ran.profiles == [expected and expected.format(home=home)] * 2
    # On any profile: none of its memory goes to the model, and no transcript of a call is left in it.
    assert [json.loads(settings or "{}") for settings in ran.settings] == [{"autoMemoryEnabled": False}] * 2
    assert ran.extra_args == [{"no-session-persistence": None}] * 2


def test_classifier__when_the_project_file_cannot_be_read__then_refused_naming_it_before_any_model_call(tmp_path):
    project_file = tmp_path.resolve() / ".harness" / "project.json"
    project_file.parent.mkdir()
    project_file.write_text("{")

    ran = run_classifier(tmp_path, "security", [])

    assert (ran.exit_code, ran.stdout) == (EXIT_REFUSED, "")
    assert f"{project_file}: not valid JSON" in ran.stderr
