"""`harness converse-clear <id>`: a killed conversation write's leftovers taken out of the working tree, and nothing committed.

The leftovers are what a killed `harness owner converse` leaves; the command is entered as a person enters it, with no proof.
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from kit.tests.conversation_runs import (
    GIT_TIMEOUT_ONE_SECOND,
    KILLED_FILE,
    KILLED_LINE,
    MEMORY_RECORDS,
    NEWEST_FILE,
    NEWEST_STAMP,
    QUESTION_ID,
    QUESTION_TEXT,
    RECORD_FILES,
    conversation_project,
    conversations_of,
    git_shim,
    head_sha,
    hold_index_lock,
    leave_killed_block,
    leave_killed_file,
    leave_killed_line,
    memory_of,
    memory_tree,
    read_memory_file,
)
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import harness_project, memory_commit_count, run_harness

CLEAR_CALL = ["converse-clear", QUESTION_ID]
HOST_EDIT = "a host edit\n"
RECORD_FILE = RECORD_FILES[QUESTION_ID]
NOTHING_COMMITTED = "nothing was committed"
LOCK_HELD_SECONDS = 0.5  # long enough that a run which refused at once would do so while the lock is still held
UNKNOWN_QUESTION_ID = "Q-billing-0099"
QUOTED_FOLDER = "équipe billing"  # git quotes a non-ASCII name in plain output, and a space splits it


@pytest.fixture
def project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return conversation_project(tmp_path, git_environ)


def leave_killed_write(project: Path, git_environ: dict[str, str], staged: bool) -> None:
    """The file and the line of a killed `--new` write, left as the kill left them: in the working tree, or already staged."""
    leave_killed_file(project)
    leave_killed_line(project)
    if staged:
        git_lines(memory_of(project), git_environ, "add", "--", KILLED_FILE, RECORD_FILE)


@pytest.mark.parametrize("staged", [False, True], ids=["in the working tree", "staged by the killed git add"])
def test_converse_clear__when_a_killed_write_left_its_file_and_line__then_both_go_and_nothing_is_committed(project, git_environ, staged):
    committed_record = read_memory_file(project, RECORD_FILE)
    leave_killed_write(project, git_environ, staged)
    head_before, commits_before = head_sha(project, git_environ), memory_commit_count(project, git_environ)

    cleared = run_harness(project, git_environ, CLEAR_CALL)

    assert cleared.exit_code == 0, cleared
    assert "cleared 2 leftover(s)" in cleared.stdout.splitlines()[-1] and NOTHING_COMMITTED in cleared.stdout.splitlines()[-1], cleared.stdout
    assert all(named in cleared.stdout for named in (KILLED_FILE, KILLED_LINE.strip())), cleared.stdout
    assert not (memory_of(project) / KILLED_FILE).exists()
    assert read_memory_file(project, RECORD_FILE) == committed_record
    assert head_sha(project, git_environ) == head_before
    assert memory_commit_count(project, git_environ) == commits_before
    assert git_lines(memory_of(project), git_environ, "status", "--porcelain") == []


def test_converse_clear__when_a_killed_append_changed_a_tracked_file__then_it_is_back_as_head_holds_it_and_the_status_is_clean(tmp_path, git_environ):
    project = conversation_project(tmp_path, git_environ, conversations_of(QUESTION_ID, [NEWEST_STAMP]))
    committed_conversation = read_memory_file(project, NEWEST_FILE)
    leave_killed_block(project)
    head_before = head_sha(project, git_environ)

    cleared = run_harness(project, git_environ, CLEAR_CALL)
    again = run_harness(project, git_environ, CLEAR_CALL)

    assert cleared.exit_code == 0, cleared
    assert "cleared 1 leftover(s)" in cleared.stdout and NOTHING_COMMITTED in cleared.stdout, cleared.stdout
    assert read_memory_file(project, NEWEST_FILE) == committed_conversation
    assert git_lines(memory_of(project), git_environ, "status", "--porcelain") == []
    assert head_sha(project, git_environ) == head_before
    assert (again.exit_code, again.stdout.strip()) == (0, f"nothing to clear for {QUESTION_ID}"), again


def test_converse_clear__when_the_record_holds_another_writers_change__then_it_is_refused_and_every_byte_stays(project, git_environ):
    leave_killed_write(project, git_environ, staged=False)
    record = memory_of(project) / RECORD_FILE
    record.write_text(record.read_text() + HOST_EDIT)
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    refused = run_harness(project, git_environ, CLEAR_CALL)

    assert refused.exit_code == 1, refused
    assert "has uncommitted changes from another harness write" in refused.stderr and f"run harness converse-clear {QUESTION_ID} again" in refused.stderr, refused.stderr
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before


def test_converse_clear__when_the_record_changes_after_it_was_checked__then_it_is_refused_and_the_leftovers_and_the_edit_stay(project, git_environ, tmp_path):
    leave_killed_write(project, git_environ, staged=False)
    record = memory_of(project) / RECORD_FILE
    marker = tmp_path / "edited"
    # a second writer's change landing when the command asks git for the tree's status, after it has read the record
    shim = git_shim(tmp_path / "shim", git_environ, f'[ "$3" = "status" ] && [ ! -e "{marker}" ] && : > "{marker}" && printf \'{HOST_EDIT}\' >> "{record}"')
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    refused = run_harness(project, {**git_environ, "PATH": f"{shim}:{git_environ['PATH']}"}, CLEAR_CALL)

    assert marker.exists(), "the stand-in git never saw the command ask for the status"
    assert refused.exit_code == 1, refused
    assert "changed while its leftovers were being cleared" in refused.stderr and f"run harness converse-clear {QUESTION_ID} again" in refused.stderr, refused.stderr
    assert memory_tree(project) == {**tree_before, RECORD_FILE: tree_before[RECORD_FILE] + HOST_EDIT.encode()}
    assert head_sha(project, git_environ) == head_before


def test_converse_clear__when_head_names_a_file_it_does_not_hold__then_nothing_is_cleared_and_the_file_is_kept(tmp_path, git_environ):
    record_text = f"{QUESTION_TEXT.rstrip(chr(10))}\n\n## Conversations\n{KILLED_LINE}"
    project = conversation_project(tmp_path, git_environ, {RECORD_FILE: record_text})
    leave_killed_file(project)
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    cleared = run_harness(project, git_environ, CLEAR_CALL)

    assert (cleared.exit_code, cleared.stdout.strip()) == (0, f"nothing to clear for {QUESTION_ID}"), cleared
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before


def test_converse_clear__when_the_index_lock_never_clears__then_it_is_refused_naming_the_wait_and_nothing_is_touched(project, git_environ):
    leave_killed_write(project, git_environ, staged=False)
    hold_index_lock(project)
    tree_before = memory_tree(project)

    refused = run_harness(project, {**git_environ, **GIT_TIMEOUT_ONE_SECOND}, CLEAR_CALL)

    assert refused.exit_code == 1, refused
    assert "git index is locked by another write" in refused.stderr and f"run harness converse-clear {QUESTION_ID} again in a minute" in refused.stderr, refused.stderr
    assert memory_tree(project) == tree_before


def test_converse_clear__when_git_holds_its_index_lock_at_the_start__then_it_waits_for_the_lock_and_clears(project, git_environ):
    leave_killed_write(project, git_environ, staged=False)
    lock = hold_index_lock(project)
    release = threading.Timer(LOCK_HELD_SECONDS, lock.unlink)
    release.start()
    try:
        cleared = run_harness(project, git_environ, CLEAR_CALL)
    finally:
        release.cancel()

    assert cleared.exit_code == 0, cleared
    assert "cleared 2 leftover(s)" in cleared.stdout, cleared.stdout
    assert not lock.exists()
    assert git_lines(memory_of(project), git_environ, "status", "--porcelain") == []


def test_converse_clear__when_the_record_is_not_in_the_memory__then_it_is_refused_naming_the_id_and_harness_doctor(project, git_environ):
    tree_before = memory_tree(project)

    refused = run_harness(project, git_environ, ["converse-clear", UNKNOWN_QUESTION_ID])

    assert refused.exit_code == 1, refused
    assert f"no record {UNKNOWN_QUESTION_ID} in the memory" in refused.stderr and "harness doctor" in refused.stderr, refused.stderr
    assert memory_tree(project) == tree_before


def test_converse_clear__when_the_record_lies_in_a_folder_whose_name_git_quotes_and_splits__then_the_record_goes_back_to_head(tmp_path, git_environ):
    memory_folder = f"{QUOTED_FOLDER}/"
    project = harness_project(tmp_path, git_environ, {**{memory_folder + path: text for path, text in MEMORY_RECORDS.items()}, ".gitignore": ".lock\n"})
    memory = memory_of(project) / QUOTED_FOLDER
    record = memory / RECORD_FILE
    committed_record = record.read_text()
    record.write_text(f"{committed_record.rstrip(chr(10))}\n\n## Conversations\n{KILLED_LINE}")
    environ = {**git_environ, "HARNESS_MEMORY_ROOT": str(memory)}

    cleared = run_harness(project, environ, CLEAR_CALL)

    assert cleared.exit_code == 0, cleared
    assert "cleared 1 leftover(s)" in cleared.stdout, cleared.stdout
    assert record.read_text() == committed_record
    assert git_lines(memory_of(project), git_environ, "status", "--porcelain") == []
