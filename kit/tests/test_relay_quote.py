"""The relay check binds an owner's typed line to the escalation id he was shown under the rules a question id meets.

Each test writes the checked transcript line as the owner's session leaves it and runs the project's installed copy of
`check_relay_quote.py` on it, with the live memory pinned to the project's own repo so the check reads a fixed state.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from helm_kit.runner import CommandResult
from kit.tests.escalation_runs import (
    MEMORY_FOLDER,
    MODULE,
    PROFILE_FOLDER,
    laid_out_project,
    run_project_script,
    slash_command_entry,
    typed_entry,
    write_transcript,
)

RELAY_CHECK = "check_relay_quote.py"
SESSION_ID = "3b7c1e52-9a4d-4f60-8e21-6d0c5a9f7b13"
OTHER_SESSION_ID = "9f0e2d41-7c6b-4a58-9d13-2b8e4c6a1f05"
REC_TAG = "rec:f8668dbe"
OTHER_REC_TAG = "rec:0a1b2c3d"
QUESTION_ID = f"Q-{MODULE}-0001"
EXIT_ACCEPTED, EXIT_REFUSED = 0, 1


def check_relay(
    tmp_path: Path, environ: dict[str, str], typed: str, *question: str, start: tuple[dict, ...] = (slash_command_entry(SESSION_ID),),
    line: dict | None = None,
) -> CommandResult:
    """The script run on the line where the owner typed `typed`, or on `line` when one is given, after the lines in `start`."""
    project = laid_out_project(tmp_path, environ)
    profile = tmp_path.resolve() / PROFILE_FOLDER
    transcript = write_transcript(profile, SESSION_ID, [*start, line or typed_entry(SESSION_ID, typed)])
    live = {**environ, "HELM_LIVE_MEMORY": str(project / MEMORY_FOLDER)}
    return run_project_script(project, live, RELAY_CHECK, [str(transcript), str(len(start) + 1), typed, *question])


TYPED = "we ship option A on Monday"
OWNER_LINE = typed_entry(SESSION_ID, TYPED)
STAMPED_LINE = {**OWNER_LINE, "promptSource": "sdk", "turnOrigin": "sdk"}
PROGRAM_LINE = {name: value for name, value in STAMPED_LINE.items() if name != "origin"}  # as the Agent SDK writes a program's prompt


# Red when `entry_problem` stops reading the origin, or stops reading turnOrigin.
@pytest.mark.parametrize(("line", "exit_code", "said"), [
    (OWNER_LINE, EXIT_ACCEPTED, "the whole text the owner typed"),
    (PROGRAM_LINE, EXIT_REFUSED, "has no origin"),
    (STAMPED_LINE, EXIT_REFUSED, "turnOrigin sdk"),
], ids=["the owner typed it", "a program sent it", "a program sent it and only its origin says human"])
def test_relay_check__when_a_line_is_marked__then_only_the_owner_s_typed_line_passes(tmp_path, git_environ, line, exit_code, said):
    checked = check_relay(tmp_path, git_environ, TYPED, line=line)

    assert (checked.exit_code, said in checked.stdout) == (exit_code, True), checked


PEER_PROMPT = typed_entry(SESSION_ID, "Start on REL.", {"kind": "peer"})


# Red when the first-prompt clause of `check_quote`, or the session condition of `has_human_prompt`, is deleted.
@pytest.mark.parametrize(("earlier", "typed", "question"), [
    (PEER_PROMPT, "we ship option A", ()),
    (PEER_PROMPT, f"E-0001 we ship option A {REC_TAG}", ("--question", "E-0001")),
    (slash_command_entry(OTHER_SESSION_ID), "we ship option A", ()),
], ids=["no question", "with a question", "another session's prompt"])
def test_relay_check__when_the_line_is_the_chats_first_prompt__then_it_is_refused(tmp_path, git_environ, earlier, typed, question):
    start = (earlier,)

    checked = check_relay(tmp_path, git_environ, typed, *question, start=start)

    assert checked.exit_code == EXIT_REFUSED, checked
    assert "line 2 is the first prompt of its chat" in checked.stdout, checked


def test_relay_check__when_a_line_only_approves_without_question__then_it_is_refused(tmp_path, git_environ):
    checked = check_relay(tmp_path, git_environ, "ok, go ahead")

    assert checked.exit_code == EXIT_REFUSED, checked
    assert "line 2 is approval-only with no question" in checked.stdout, checked


def test_relay_check__when_a_line_names_an_escalation_id_without_question__then_it_is_refused_with_the_hint_to_bind_it(
    tmp_path, git_environ
):
    checked = check_relay(tmp_path, git_environ, "E-0001 we ship option A")

    assert checked.exit_code == EXIT_REFUSED, checked
    assert "re-run with --question E-0001" in checked.stdout, checked


@pytest.mark.parametrize("typed", [f"E-0001 we ship option A {REC_TAG}", f"<E-0001> we ship option A {REC_TAG}"], ids=["plain id", "id tag"])
def test_relay_check__when_a_line_names_one_escalation_id_one_rec_tag_and_words__then_it_binds_with_the_recommendation_statement(
    tmp_path, git_environ, typed
):
    checked = check_relay(tmp_path, git_environ, typed, "--question", "E-0001")

    assert checked.exit_code == EXIT_ACCEPTED, checked
    expected = f"statement: {typed} → answers E-0001 ({REC_TAG}): <the Recommendation section quoted from the escalation file>"
    assert expected in checked.stdout.splitlines(), checked


@pytest.mark.parametrize(
    ("question", "typed", "broken"),
    [
        ("E-0001", f"E-0001 / {QUESTION_ID} we ship option A {REC_TAG}", "names several ids"),
        ("E-0001", f"E-0002 we ship option A {REC_TAG}", "does not name E-0001"),
        ("E-0001", f"escalations/E-0001 we ship option A {REC_TAG}", "does not name E-0001"),
        ("E-0001", f"E-0001.md we ship option A {REC_TAG}", "does not name E-0001"),
        ("E-0001", f"answer E-0001 {REC_TAG}", "holds no words beyond its id and rec tag"),
        ("E-0001", "E-0001 we ship option A", "carries no rec tag"),
        ("E-0001", f"E-0001 we ship option A {REC_TAG} {OTHER_REC_TAG}", "carries several rec tags"),
        ("E-0001", f"E-0001 {REC_TAG}", "holds no words beyond its id and rec tag"),
        ("E-0001", f"<E-0001></E-0001> {REC_TAG}", "holds no words beyond its id and rec tag"),
        (QUESTION_ID, f"{QUESTION_ID} and E-0001 we ship option A {REC_TAG}", "names several ids"),
    ],
    ids=["E-id and Q-id", "another E-id", "E-id ends a path", "E-id starts a file name", "band prefix only", "no rec tag", "two rec tags", "only id and tag", "only id tags and tag", "Q-id and E-id"],
)
def test_relay_check__when_the_line_breaks_a_binding_rule__then_question_binding_is_refused_naming_the_rule(
    tmp_path, git_environ, question, typed, broken
):
    checked = check_relay(tmp_path, git_environ, typed, "--question", question)

    assert checked.exit_code == EXIT_REFUSED, checked
    assert broken in checked.stdout, checked
