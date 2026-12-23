"""Helm's cursor into the control plane's writes, `harness pane-log --advance-cursor`, run as Helm runs it on a memory
the real CLI wrote."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kit.tests.conversation_runs import (
    NEW,
    OTHER_TURN_ID,
    QUESTION_ID,
    SHORT_SHA_LENGTH,
    conversation_project,
    head_sha,
    run_converse,
    turn_block,
)
from kit.tests.hook_runs import DEFAULT_STATE_FOLDER
from kit.tests.roadmap_runs import run_harness

CURSOR_PATH = Path(DEFAULT_STATE_FOLDER, "helm-pane-cursor")
NOTED_AT = "2026-01-31T08:30:00Z"
OLD_CURSOR = "an old cursor\n"


@pytest.fixture
def project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return conversation_project(tmp_path, git_environ)


# Red when the cursor takes the newest commit instead of the one Helm noted.
def test_advance_cursor__when_a_pane_write_lands_after_the_noted_commit__then_the_next_read_lists_it(project, git_environ):
    first = run_converse(project, git_environ, QUESTION_ID, turn_block(), **NEW)
    noted = head_sha(project, git_environ)
    during_the_echo = run_converse(project, git_environ, QUESTION_ID, turn_block(OTHER_TURN_ID), turn_id=OTHER_TURN_ID)
    assert (first.status, during_the_echo.status) == ("written", "written"), (first, during_the_echo)

    advanced = run_harness(project, git_environ, ["pane-log", "--advance-cursor", noted[:SHORT_SHA_LENGTH], NOTED_AT])

    assert advanced.exit_code == 0, advanced
    saved_commit, saved_time = (project / CURSOR_PATH).read_text().splitlines()
    assert (saved_commit, saved_time) == (noted, NOTED_AT)
    listed = run_harness(project, git_environ, ["pane-log", "--since", saved_commit, "--json"])
    assert [commit["sha"] for commit in json.loads(listed.stdout)["commits"]] == [head_sha(project, git_environ)], listed


# Red when either check of `advance_pane_cursor` is deleted: the commit's cases, or the time's.
@pytest.mark.parametrize(("commit", "read_at", "named"), [
    ("0000000", NOTED_AT, "unknown revision '0000000'"),
    ("", NOTED_AT, "unknown revision ''"),
    ("HEAD", "", "'' is not a UTC time"),
    ("HEAD", "2026-01-31 08:30", "'2026-01-31 08:30' is not a UTC time"),
], ids=["unknown commit", "empty commit", "empty time", "another time form"])
def test_advance_cursor__when_a_value_cannot_be_a_cursor__then_refused_naming_it(
    project, git_environ, commit, read_at, named
):
    cursor = project / CURSOR_PATH
    cursor.parent.mkdir(parents=True)
    cursor.write_text(OLD_CURSOR)

    refused = run_harness(project, git_environ, ["pane-log", "--advance-cursor", commit, read_at])

    assert refused.exit_code == 1 and named in refused.stderr, refused
    assert cursor.read_text() == OLD_CURSOR
