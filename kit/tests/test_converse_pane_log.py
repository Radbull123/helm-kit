"""A conversation turn among the control plane's writes: `harness pane-log` lists it, and the digest's Owner records table
shows one row for each conversation on each day, with its turns counted.

Every memory here is written by the real `harness owner converse`, and read through `harness pane-log` and `harness digest build`.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from kit.tests.conversation_runs import (
    NEW,
    OTHER_TURN_ID,
    QUESTION_ID,
    QUESTION_TEXT,
    RECORD_FILES,
    TITLE,
    TURN_ID,
    conversation_project,
    head_sha,
    memory_of,
    quoted_folder_project,
    record_tag,
    run_converse,
    turn_block,
)
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import run_harness

SHORT_SHA_LENGTH = 9
SUBJECT_LENGTH_LIMIT = 72  # what a commit subject keeps
STAMP_FORMAT = "%Y%m%dT%H%M%SZ"
CLOCK_POLL_SECONDS = 0.05
THIRD_TURN_ID = "0b7d41a6a2c4e8f0b1d3c5e73f2a9c0e"
HEADING_AND_TABLE_HEAD_LINES = 3  # the "## Owner records" heading, the column names and the separator row, before the first row
# Longer than the 72 characters a commit subject keeps, with the prefix `control-pane: <id> conversation turn — ` in front of it.
LONG_TITLE = "Which year the yearly billing count starts from, for the new plan we are about to sign"
CONVERSATION_ROW = [QUESTION_ID, "conversation", "control-pane"]
# The question with nothing under its tagged section, so the rec tag it gives its commits is `rec:none`.
UNTAGGED_QUESTION_TEXT = QUESTION_TEXT.replace("Count from the first invoice's year, because every later report agrees with it.\n", "")


@pytest.fixture
def project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return conversation_project(tmp_path, git_environ)


def write_turns(project: Path, git_environ: dict[str, str], count: int, title: str = TITLE) -> None:
    """One conversation of `count` turns, each written by the real command; `git_environ` may point the harness at another memory folder."""
    turn_ids = [TURN_ID, OTHER_TURN_ID, THIRD_TURN_ID][:count]
    for number, turn_id in enumerate(turn_ids):
        written = run_converse(project, git_environ, QUESTION_ID, turn_block(turn_id), turn_id=turn_id, **({**NEW, "title": title} if number == 0 else {}))
        assert written.status == "written", written


def wait_for_a_later_stamp() -> None:
    """A conversation file is named by the second it starts in: wait on the clock, not for a fixed time, until the next second."""
    started = time.strftime(STAMP_FORMAT, time.gmtime())
    while time.strftime(STAMP_FORMAT, time.gmtime()) == started:
        time.sleep(CLOCK_POLL_SECONDS)


def owner_records_rows(project: Path, git_environ: dict[str, str], memory: Path | None = None) -> list[list[str]]:
    """The cells of each row of today's digest's Owner records table, after `harness digest build`; `memory` is the folder
    when it is not the project's own."""
    today = datetime.now(UTC).date().isoformat()
    built = run_harness(project, git_environ, ["digest", "build", "--date", today])
    assert built.exit_code == 0, built
    lines = ((memory or memory_of(project)) / "digest" / f"{today}.md").read_text().splitlines()
    table = lines[lines.index("## Owner records") + HEADING_AND_TABLE_HEAD_LINES :]
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in table[: table.index("")]]


def test_pane_log__when_a_turn_was_written__then_the_commit_is_listed_as_a_control_pane_write_not_a_flagged_one(project, git_environ):
    before = head_sha(project, git_environ)
    tag = record_tag(project, git_environ, QUESTION_ID)
    write_turns(project, git_environ, 1)

    listed = run_harness(project, git_environ, ["pane-log", "--since", before, "--json"])

    assert listed.exit_code == 0, listed
    answer = json.loads(listed.stdout)
    assert answer["flagged"] == []
    [commit] = answer["commits"]
    assert (commit["sha"], commit["rec_tag"]) == (head_sha(project, git_environ), tag)
    assert commit["subject"] == f"control-pane: {QUESTION_ID} conversation turn — {TITLE}"
    assert commit["records"] == [QUESTION_ID]


def test_digest__when_a_conversation_has_three_turns_on_one_day__then_its_owner_records_table_has_one_row_counting_them(project, git_environ):
    assert len(f"control-pane: {QUESTION_ID} conversation turn — {LONG_TITLE}") > SUBJECT_LENGTH_LIMIT  # the commit subject cuts this title
    write_turns(project, git_environ, 3, LONG_TITLE)
    last_turn = head_sha(project, git_environ)

    rows = owner_records_rows(project, git_environ)

    conversation_rows = [row for row in rows if row[:3] == CONVERSATION_ROW]
    assert conversation_rows == [[*CONVERSATION_ROW, f"3 turn(s): {LONG_TITLE}", last_turn[:SHORT_SHA_LENGTH]]], rows


def test_digest__when_the_memory_lies_in_a_folder_whose_name_git_quotes_and_splits__then_the_conversation_row_keeps_its_title(tmp_path, git_environ):
    project, folder_environ = quoted_folder_project(tmp_path, git_environ)
    environ = {**git_environ, **folder_environ}
    write_turns(project, environ, 1)

    rows = owner_records_rows(project, environ, Path(folder_environ["HARNESS_MEMORY_ROOT"]))

    assert [row[3] for row in rows if row[:3] == CONVERSATION_ROW] == [f"1 turn(s): {TITLE}"], rows


def test_digest__when_a_record_has_two_conversations_on_one_day__then_each_has_its_own_row(project, git_environ):
    write_turns(project, git_environ, 1)
    wait_for_a_later_stamp()  # the second conversation's file must not take the first one's name
    second = run_converse(project, git_environ, QUESTION_ID, turn_block(OTHER_TURN_ID), turn_id=OTHER_TURN_ID, **NEW)
    assert second.status == "written", second

    rows = owner_records_rows(project, git_environ)

    assert [row[3] for row in rows if row[:3] == CONVERSATION_ROW] == [f"1 turn(s): {TITLE}"] * 2, rows


def test_digest__when_a_lone_pane_claim_names_the_same_question__then_it_keeps_its_own_row_beside_the_conversation_row(project, git_environ):
    tag = record_tag(project, git_environ, QUESTION_ID)
    claim = f"control-pane: {QUESTION_ID} claim — {TITLE}\n\nClaimed for processing.\n\nChannel: control-pane\nRec-Tag: {tag}\n"
    git_lines(memory_of(project), git_environ, "commit", "--allow-empty", "--quiet", "-m", claim)
    claim_sha = head_sha(project, git_environ)
    write_turns(project, git_environ, 1)

    rows = owner_records_rows(project, git_environ)

    assert sorted(row[1] for row in rows if row[0] == QUESTION_ID) == ["claim", "conversation"], rows
    assert [QUESTION_ID, "claim", "control-pane", "claimed", claim_sha[:SHORT_SHA_LENGTH]] in rows


def test_pane_log__when_the_record_has_no_tagged_section__then_its_turns_are_control_pane_writes(tmp_path, git_environ):
    project = conversation_project(tmp_path, git_environ, {RECORD_FILES[QUESTION_ID]: UNTAGGED_QUESTION_TEXT})
    assert record_tag(project, git_environ, QUESTION_ID) == "rec:none"
    before = head_sha(project, git_environ)
    write_turns(project, git_environ, 2)

    listed = run_harness(project, git_environ, ["pane-log", "--since", before, "--json"])

    assert listed.exit_code == 0, listed
    answer = json.loads(listed.stdout)
    assert (len(answer["commits"]), answer["flagged"]) == (2, [])
    conversation_rows = [row for row in owner_records_rows(project, git_environ) if row[:3] == CONVERSATION_ROW]
    assert [row[3] for row in conversation_rows] == [f"2 turn(s): {TITLE}"], conversation_rows


def test_pane_log__when_a_claim_carries_rec_none__then_it_is_still_flagged(project, git_environ):
    before = head_sha(project, git_environ)
    claim = f"control-pane: {QUESTION_ID} claim — {TITLE}\n\nClaimed for processing.\n\nChannel: control-pane\nRec-Tag: rec:none\n"
    git_lines(memory_of(project), git_environ, "commit", "--allow-empty", "--quiet", "-m", claim)

    listed = run_harness(project, git_environ, ["pane-log", "--since", before, "--json"])

    assert listed.exit_code == 0, listed
    answer = json.loads(listed.stdout)
    assert (answer["commits"], [commit["sha"] for commit in answer["flagged"]]) == ([], [head_sha(project, git_environ)])
