"""What the PreCompact gate does with an automatic compaction, run as Claude Code runs it: a hook process on a real
transcript, with the handoff files and the state folder of a real project."""

from __future__ import annotations

import json
import os
import stat
from datetime import timedelta
from typing import NamedTuple

import pytest

from kit.tests.compaction_runs import FORCED_LOG, GATE_HOOK, SESSION_ID, STATE_FOLDER, Conversation
from kit.tests.hook_runs import (
    LEAD_AGENT,
    HookRun,
    give_environment,
    hook_file_of,
    installed_project,
    main_agent_fields,
    run_blocking_hook,
    run_shell,
    template_entries,
)

HANDOFF_RULE_FRAGMENTS = ("HANDOFF-<slug>-<YYYY-MM-DD>.md", "full id")
SECOND = timedelta(seconds=1)
RECORD_FILE_MODE = 0o600


class Expected(NamedTuple):
    exit_code: int
    outcome: str | None  # the outcome the gate recorded for the allow; None when it recorded none
    forced: tuple[str, ...] = ()  # the reasons of the forced-compaction log's lines, in order


Scenario = tuple[HookRun, Expected]


def manual_compaction_at_630k(c: Conversation) -> Scenario:
    c.context(630_000, 30)
    return c.compact("manual"), Expected(0, None)


def sub_agent_compaction_at_630k(c: Conversation) -> Scenario:
    c.context(630_000, 30)
    return c.compact(agent_id="agent-1"), Expected(0, None)


def lead_agent_compaction_at_630k_with_no_handoff(c: Conversation) -> Scenario:
    c.context(630_000, 30)
    return c.compact(**main_agent_fields(LEAD_AGENT)), Expected(2, None)


def one_token_under_the_soft_limit(c: Conversation) -> Scenario:
    c.context(599_999, 5)
    return c.compact(), Expected(0, "below_limit", ("near_limit",))


def at_the_lower_edge_of_the_near_limit_band(c: Conversation) -> Scenario:
    c.context(567_000, 5)
    return c.compact(), Expected(0, "below_limit", ("near_limit",))


def one_token_under_the_near_limit_band(c: Conversation) -> Scenario:
    c.context(566_999, 5)
    return c.compact(), Expected(0, "below_limit")


def in_the_near_limit_band_a_minute_before_the_idle_age(c: Conversation) -> Scenario:
    c.context(567_000, 49)
    return c.compact(), Expected(0, "below_limit", ("near_limit",))


def in_the_near_limit_band_at_the_idle_age(c: Conversation) -> Scenario:
    c.context(567_000, 50)
    return c.compact(), Expected(0, "below_limit")


def at_the_soft_limit_with_no_handoff(c: Conversation) -> Scenario:
    c.context(600_000, 30)
    return c.compact(), Expected(2, None)


def handoff_one_second_after_the_crossing(c: Conversation) -> Scenario:
    crossing = c.context(630_000, 30)
    c.handoff(crossing + SECOND)
    return c.compact(), Expected(0, "handoff")


def handoff_written_the_moment_the_context_crossed(c: Conversation) -> Scenario:
    crossing = c.context(630_000, 30)
    c.handoff(crossing)  # a handoff must be newer than the crossing: the same instant is not
    return c.compact(), Expected(2, None)


def handoff_one_second_before_the_crossing(c: Conversation) -> Scenario:
    crossing = c.context(630_000, 30)
    c.handoff(crossing - SECOND)
    return c.compact(), Expected(2, None)


def handoff_that_does_not_name_the_session(c: Conversation) -> Scenario:
    crossing = c.context(630_000, 30)
    c.handoff(crossing + SECOND, first_line="Handoff of another session")
    return c.compact(), Expected(2, None)


def handoff_that_names_the_session_only_after_its_first_line(c: Conversation) -> Scenario:
    crossing = c.context(630_000, 30)
    c.handoff(crossing + SECOND, first_line="Handoff of another session", later_lines=f"session {SESSION_ID}")
    return c.compact(), Expected(2, None)


def a_transcript_whose_last_line_is_cut_off(c: Conversation) -> Scenario:
    c.context(630_000, 30)
    with c.transcript.open("a") as transcript:
        transcript.write('{"type": "assistant", "timestamp": "2026-01-01T00:00')  # the line Claude Code was still writing
    return c.compact(), Expected(2, None)


def first_cycles_handoff_in_the_second_cycle(c: Conversation) -> Scenario:
    first = c.context(630_000, 50)
    c.handoff(first + 5 * SECOND)
    c.context(30_000, 40)  # the compaction dropped the context
    c.context(640_000, 30)
    return c.compact(), Expected(2, None)


def same_file_edited_after_the_second_crossing(c: Conversation) -> Scenario:
    first = c.context(630_000, 50)
    c.handoff(first + 5 * SECOND)
    c.context(30_000, 40)
    second = c.context(640_000, 30)
    c.handoff(second + SECOND)
    return c.compact(), Expected(0, "handoff")


def one_token_under_the_ceiling(c: Conversation) -> Scenario:
    c.context(659_999, 30)
    return c.compact(), Expected(2, None)


def at_the_ceiling(c: Conversation) -> Scenario:
    c.context(660_000, 30)
    return c.compact(), Expected(0, "ceiling", ("ceiling",))


def a_counting_handoff_at_the_ceiling(c: Conversation) -> Scenario:
    crossing = c.context(660_000, 30)
    c.handoff(crossing + SECOND)
    return c.compact(), Expected(0, "handoff")  # the handoff row comes first, so nothing is logged as forced


def second_attempt_with_no_new_usage_point(c: Conversation) -> Scenario:
    c.context(630_000, 30)
    assert c.compact().exit_code == 2
    return c.compact(), Expected(0, "no_new_usage", ("no_new_usage",))


def second_attempt_after_a_new_usage_point(c: Conversation) -> Scenario:
    c.context(630_000, 30)
    assert c.compact().exit_code == 2
    c.context(640_000, 20)
    return c.compact(), Expected(2, None)


def a_blocked_compaction_is_retried_and_allowed_at_the_ceiling(c: Conversation) -> Scenario:
    c.context(630_000, 30)
    assert c.compact().exit_code == 2
    c.context(660_000, 20)
    return c.compact(), Expected(0, "ceiling", ("ceiling",))


SCENARIOS = [
    manual_compaction_at_630k,
    sub_agent_compaction_at_630k,
    lead_agent_compaction_at_630k_with_no_handoff,
    one_token_under_the_soft_limit,
    at_the_lower_edge_of_the_near_limit_band,
    one_token_under_the_near_limit_band,
    in_the_near_limit_band_a_minute_before_the_idle_age,
    in_the_near_limit_band_at_the_idle_age,
    at_the_soft_limit_with_no_handoff,
    handoff_one_second_after_the_crossing,
    handoff_written_the_moment_the_context_crossed,
    handoff_one_second_before_the_crossing,
    handoff_that_does_not_name_the_session,
    handoff_that_names_the_session_only_after_its_first_line,
    a_transcript_whose_last_line_is_cut_off,
    first_cycles_handoff_in_the_second_cycle,
    same_file_edited_after_the_second_crossing,
    one_token_under_the_ceiling,
    at_the_ceiling,
    a_counting_handoff_at_the_ceiling,
    second_attempt_with_no_new_usage_point,
    second_attempt_after_a_new_usage_point,
    a_blocked_compaction_is_retried_and_allowed_at_the_ceiling,
]


# Red when, in a scratch copy, the first line of `compaction_verdict` is deleted or two rows swap places.
@pytest.mark.parametrize("scenario", SCENARIOS, ids=[scenario.__name__.replace("_", " ") for scenario in SCENARIOS])
def test_gate__when_a_compaction_is_attempted__then_the_first_matching_row_decides(conversation, scenario):
    run, expected = scenario(conversation)
    assert run.exit_code == expected.exit_code, run
    record = conversation.state()
    recorded = record["allowed"]["outcome"] if record and record["allowed"] else None
    assert recorded == expected.outcome
    assert [line["reason"] for line in conversation.forced()] == list(expected.forced)
    # a forced line names the session that was compacted
    assert {line["session_id"] for line in conversation.forced()} <= {SESSION_ID}
    if record:
        assert stat.S_IMODE(conversation.record_file().stat().st_mode) == RECORD_FILE_MODE, "a record is for its owner only"
    if expected.exit_code == 2:
        assert all(fragment in run.errors for fragment in HANDOFF_RULE_FRAGMENTS), run.errors
    if expected.exit_code == 0 and expected.outcome is None:
        assert run.stdout == "", "a compaction the gate does not govern gets no instructions"
    if expected.exit_code == 0 and expected.outcome is not None:
        # every compaction the gate lets through prints its instructions, and a fault in printing them is no silent one
        assert f"Session id: {SESSION_ID}" in run.stdout.splitlines(), run
        assert run.errors == ""


def a_payload_that_is_not_json(tmp_path, git_environ) -> HookRun:
    return run_blocking_hook(installed_project(tmp_path / "project"), GATE_HOOK, "{", git_environ)


def a_transcript_that_is_missing(tmp_path, git_environ) -> HookRun:
    conversation = Conversation(installed_project(tmp_path / "project"), git_environ)
    conversation.transcript.unlink()
    return conversation.compact()


def an_auto_compact_block_that_is_malformed(tmp_path, git_environ) -> HookRun:
    conversation = Conversation(installed_project(tmp_path / "project", auto_compact={"enable": True}), git_environ)
    conversation.context(630_000, 30)
    return conversation.compact()


FAULTS = [
    a_payload_that_is_not_json,
    a_transcript_that_is_missing,
    an_auto_compact_block_that_is_malformed,
]


# Red when, in a scratch copy, `main` returns `gate`'s fault instead of 0: every case then ends in a traceback and exit 1.
@pytest.mark.parametrize("fault", FAULTS, ids=[fault.__name__.replace("_", " ") for fault in FAULTS])
def test_gate__when_it_cannot_read_its_input__then_the_compaction_goes_through(tmp_path, git_environ, fault):
    run = fault(tmp_path, git_environ)
    assert (run.exit_code, run.stdout) == (0, "")
    assert run.errors.startswith("compaction_gate: "), run.errors


# Red when, in a scratch copy, `gate` prints the instructions after the record is written, or lets the block's write fault
# end the hook before they are printed: the compaction goes through with none.
@pytest.mark.parametrize(("tokens", "outcome_asked_for"), [(630_000, "a block"), (660_000, "an allow")], ids=["at a block", "at an allow"])
def test_gate__when_it_cannot_write_its_record__then_the_compaction_goes_through_with_its_instructions(
    conversation, tokens, outcome_asked_for
):
    conversation.context(tokens, 30)
    (conversation.project / STATE_FOLDER).write_text("a file stands where the folder should be\n")
    run = conversation.compact()
    assert run.exit_code == 0, f"{outcome_asked_for}: {run}"
    assert f"Session id: {SESSION_ID}" in run.stdout.splitlines(), run
    assert run.errors.startswith("compaction_gate: "), run.errors


# Red when, in a scratch copy, `gate` catches only OSError around the block's record write: the session id that is no file
# name raises ValueError there, and the compaction goes through with none of its instructions.
def test_gate__when_the_session_id_is_no_file_name__then_the_compaction_goes_through_with_its_instructions(
    tmp_path, git_environ
):
    project = installed_project(tmp_path / "project")
    conversation = Conversation(project, git_environ, session_id="../../escape")
    conversation.context(630_000, 30)
    run = conversation.compact()
    # `<state>/compaction/../../escape.json` is `<project>/.harness/escape.json`
    assert not (project / ".harness" / "escape.json").exists()
    assert run.exit_code == 0, run
    assert "Session id: ../../escape" in run.stdout.splitlines(), run
    assert run.errors.startswith("compaction_gate: "), run.errors


# Red when, in a scratch copy, the state files are opened without O_NOFOLLOW: the log's line lands in the victim.
def test_gate__when_the_forced_log_is_a_link_to_another_file__then_that_file_is_untouched_and_the_compaction_goes_through(
    conversation, tmp_path
):
    conversation.context(660_000, 30)
    victim = tmp_path / "victim.txt"
    victim.write_text("keep me\n")
    log = conversation.project / STATE_FOLDER / FORCED_LOG
    log.parent.mkdir(parents=True)
    log.symlink_to(victim)
    run = conversation.compact()
    assert victim.read_text() == "keep me\n"
    assert run.exit_code == 0 and run.errors.startswith("compaction_gate: "), run


# Red when, in a scratch copy, a record is read without O_NOFOLLOW: the link's target is taken for the session's record, the
# valve sees an earlier block at this usage point, and the second attempt is let through.
def test_gate__when_the_record_is_a_link_to_another_file__then_it_is_no_record_and_the_gate_blocks_afresh(
    conversation, tmp_path
):
    conversation.context(630_000, 30)
    assert conversation.compact().exit_code == 2
    victim = tmp_path / "victim.json"
    conversation.record_file().replace(victim)
    conversation.record_file().symlink_to(victim)
    run = conversation.compact()
    assert run.exit_code == 2, run
    assert json.loads(victim.read_text())["blocked"]["attempts"] == 1, "the link's target is left as it was"


INVENTED_TOKEN = "zebra-launch-codeword"
INSTRUCTION_CHARACTER_LIMIT = 2_000
KEPT_IN_THE_SUMMARY = (
    "session id", "loop", "skill", "pull request", "sub-agent", "next step",
    "stopped its loop", "waits on", "owner", "by whom",
)
WITHOUT_A_HANDOFF_ASK = "critical path"


class Instructions(NamedTuple):
    run: HookRun
    handoff_line: str  # what the instructions must say about the handoff: its path, or that there is none


def with_a_handoff(c: Conversation) -> Instructions:
    crossing = c.context(630_000, 30)
    path = c.handoff(crossing + SECOND, first_line=f"Handoff of session {SESSION_ID} {INVENTED_TOKEN}")
    return Instructions(c.compact(), str(path))


def at_the_ceiling_with_no_handoff(c: Conversation) -> Instructions:
    c.context(660_000, 30)
    return Instructions(c.compact(), "no handoff")


def at_a_repeated_attempt_with_no_handoff(c: Conversation) -> Instructions:
    c.context(630_000, 30)
    assert c.compact().exit_code == 2
    return Instructions(c.compact(), "no handoff")


def below_the_soft_limit(c: Conversation) -> Instructions:
    c.context(599_999, 5)
    return Instructions(c.compact(), "no handoff")


# Red when, in a scratch copy, the instructions hold the handoff's first line, or `gate` prints nothing.
@pytest.mark.parametrize("scenario", [with_a_handoff, at_the_ceiling_with_no_handoff], ids=["with a handoff", "at the ceiling"])
def test_gate__when_it_lets_a_compaction_through__then_the_instructions_name_the_handoff_by_path_and_never_quote_it(conversation, scenario):
    run, handoff_line = scenario(conversation)
    assert run.exit_code == 0
    assert handoff_line in run.stdout
    assert INVENTED_TOKEN not in run.stdout


# Red when, in a scratch copy, a line of the list is dropped from SUMMARY_INSTRUCTIONS or the text passes 2,000 characters.
@pytest.mark.parametrize("scenario", [with_a_handoff, at_the_ceiling_with_no_handoff], ids=["with a handoff", "at the ceiling"])
def test_gate__when_it_lets_a_compaction_through__then_the_instructions_ask_the_summary_to_keep_the_loop(conversation, scenario):
    run, _ = scenario(conversation)
    assert len(run.stdout) <= INSTRUCTION_CHARACTER_LIMIT
    assert [word for word in KEPT_IN_THE_SUMMARY if word not in run.stdout.lower()] == []


# Red when, in a scratch copy, `summary_instructions` adds WITHOUT_A_HANDOFF for a handoff or a below-limit compaction.
@pytest.mark.parametrize(
    ("scenario", "asks_for_the_critical_path"),
    [
        (with_a_handoff, False),
        (below_the_soft_limit, False),
        (at_the_ceiling_with_no_handoff, True),
        (at_a_repeated_attempt_with_no_handoff, True),
    ],
    ids=["with a handoff", "below the soft limit", "at the ceiling", "at a repeated attempt"],
)
def test_gate__when_a_compaction_is_forced_through__then_the_instructions_ask_for_the_critical_path(
    conversation, scenario, asks_for_the_critical_path
):
    run, _ = scenario(conversation)
    assert (WITHOUT_A_HANDOFF_ASK in run.stdout) is asks_for_the_critical_path


PRECOMPACT_COMMANDS = [command for _, command in template_entries("PreCompact")]


def a_missing_file(hook_file) -> None:
    assert not hook_file.exists()


def an_unreadable_file(hook_file) -> None:
    hook_file.write_text("raise SystemExit(0)\n")
    hook_file.chmod(0o000)


# Red when, in a scratch copy, a PreCompact command runs `"$p" "$f"` with no file test, or tests `-f` where it needs
# `-r`: the interpreter then exits 2 on the file it cannot open, which blocks the compaction.
@pytest.mark.parametrize("hook_command", PRECOMPACT_COMMANDS, ids=[hook_file_of(command) for command in PRECOMPACT_COMMANDS])
@pytest.mark.parametrize("prepare", [
    a_missing_file,
    pytest.param(an_unreadable_file, marks=pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file whatever its mode, so nothing is unreadable")),
], ids=["the file is missing", "the file cannot be read"])
def test_precompact_command__when_its_hook_file_cannot_run__then_the_compaction_goes_through_and_the_file_is_named(
    tmp_path, git_environ, hook_command, prepare
):
    project = tmp_path / "project"
    hook_file = project / "harness" / "hooks" / hook_file_of(hook_command)
    hook_file.parent.mkdir(parents=True)
    give_environment(project)
    prepare(hook_file)
    outcome = run_shell(hook_command, project, git_environ)
    assert outcome.exit_code == 0
    assert str(hook_file) in outcome.output["systemMessage"]
