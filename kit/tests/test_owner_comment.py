"""`harness owner comment`: the owner's comment from the control plane, one commit with the pane's trailers, written once for one
turn id.

Each rule is entered by the real command in its own process, over a real git memory, with a proof made the way the Control
Plane makes one.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kit.tests.conversation_runs import (
    FEATURE_ID,
    GIT_TIMEOUT_ONE_SECOND,
    QUESTION_ID,
    SHORT_SHA_LENGTH,
    SLOWER_THAN_THE_TIMEOUT_SECONDS,
    TURN_ID,
    git_shim,
    head_sha,
    memory_of,
    memory_tree,
    owner_records_rows,
    run_owner_comment,
    thread_entries,
    thread_line,
    thread_path,
    thread_project,
)
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import MODULE, memory_commit_count, run_harness

COMMENT = "Start with the command line half.\nThe page can wait."
OWNER = {"kind": "owner", "label": "Anna"}
THREAD = thread_path(QUESTION_ID)
ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"


@pytest.fixture
def project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return thread_project(tmp_path / "memory", git_environ)


@pytest.mark.parametrize("record_id", [QUESTION_ID, FEATURE_ID])
def test_owner_comment__when_the_owner_comments__then_one_control_plane_commit_adds_an_entry_whose_author_is_the_owner(project, git_environ, record_id):
    commits_before = memory_commit_count(project, git_environ)

    written = run_owner_comment(project, git_environ, record_id, COMMENT)

    head = head_sha(project, git_environ)
    assert (written.result.exit_code, written.status, written.answer["records"], written.answer["refusal"]) == (0, "written", [{"step": "comment", "id": record_id, "commit": head}], ""), written
    assert written.answer["echo"] == f"Recorded via control plane: comment on {record_id}"
    assert memory_commit_count(project, git_environ) == commits_before + 1
    assert git_lines(memory_of(project), git_environ, "show", "--name-only", "--format=", "HEAD") == [thread_path(record_id)]
    message = git_lines(memory_of(project), git_environ, "log", "-1", "--format=%B")
    assert message[0].startswith(f"{MODULE}: {record_id} comment — Start with the command line")
    assert {"Channel: control-pane", "Rec-Tag: rec:none", f"Record: {record_id}"} <= set(message), message
    assert any(line.startswith("Source: Anna via control pane; ") for line in message), message
    [entry] = thread_entries(project, record_id)
    assert (entry["id"], entry["author"], entry["entry_kind"], entry["text"]) == (TURN_ID, OWNER, "comment", COMMENT)


@pytest.mark.parametrize(("call", "named"), [
    pytest.param({"with_proof": False}, "owner proof missing", id="no proof"),
    pytest.param({"signed_text": "Other words."}, "owner proof does not match this call", id="a proof signed for other words"),
])
def test_owner_comment__when_the_call_is_not_signed_as_it_arrives__then_it_is_refused_as_other_and_the_memory_is_untouched(project, git_environ, call, named):
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    refused = run_owner_comment(project, git_environ, QUESTION_ID, COMMENT, **call)

    assert (refused.result.exit_code, refused.status, refused.answer.get("refusal"), named in refused.reason) == (1, "refused", "other", True), refused
    assert (memory_tree(project), head_sha(project, git_environ)) == (tree_before, head_before)


def test_owner_comment__when_the_same_turn_id_comes_again__then_it_is_reported_written_with_no_new_commit(project, git_environ):
    assert run_owner_comment(project, git_environ, QUESTION_ID, COMMENT).status == "written"
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    repeated = run_owner_comment(project, git_environ, QUESTION_ID, COMMENT)

    assert (repeated.result.exit_code, repeated.status, repeated.answer["records"], repeated.answer["commits"]) == (0, "written", [], []), repeated
    assert repeated.answer["echo"] == f"Recorded via control plane: this comment on {QUESTION_ID} was already written; nothing new was committed"
    assert (memory_tree(project), head_sha(project, git_environ)) == (tree_before, head_before)


def test_owner_comment__when_another_writer_is_in_the_thread__then_it_is_refused_as_busy_and_the_other_line_stays(tmp_path, git_environ):
    project = thread_project(tmp_path / "memory", git_environ, {THREAD: thread_line(1)})
    thread, other_line, marker = memory_of(project) / THREAD, tmp_path / "other-line", tmp_path / "added"
    other_line.write_text(thread_line(2))
    # The other writer adds its line the moment the command lists HEAD, which is after its read of the disk and before its write.
    shim = git_shim(tmp_path / "shim", git_environ, f'[ "$3" = "ls-tree" ] && [ ! -e "{marker}" ] && : > "{marker}" && cat "{other_line}" >> "{thread}"')
    head_before = head_sha(project, git_environ)

    refused = run_owner_comment(project, git_environ, QUESTION_ID, COMMENT, path_first=shim)

    assert (refused.result.exit_code, refused.status, refused.answer["refusal"]) == (1, "refused", "busy"), refused
    assert refused.reason == f"{THREAD} changed while the comment was being written; try again"
    assert thread.read_text() == thread_line(1) + thread_line(2)
    assert head_sha(project, git_environ) == head_before


def test_owner_comment__when_a_roadmap_cannot_be_read__then_it_is_refused_as_other_naming_the_file(project, git_environ):
    roadmap_file = memory_of(project) / ROADMAP_FILE
    tree_before, head_before, mode_before = memory_tree(project), head_sha(project, git_environ), roadmap_file.stat().st_mode
    roadmap_file.chmod(0)

    try:
        refused = run_owner_comment(project, git_environ, FEATURE_ID, COMMENT)
    finally:
        roadmap_file.chmod(mode_before)

    assert (refused.result.exit_code, refused.status, refused.answer.get("refusal")) == (1, "refused", "other"), refused
    assert all(named in refused.reason for named in (ROADMAP_FILE, "cannot be read", "Permission denied")), refused.reason
    assert (memory_tree(project), head_sha(project, git_environ)) == (tree_before, head_before)


def test_owner_comment__when_git_commits_and_then_times_out__then_it_says_the_comment_may_be_written_and_the_commit_stays(tmp_path, git_environ):
    project = thread_project(tmp_path / "memory", git_environ)
    shim = git_shim(tmp_path / "shim", git_environ, f'[ "$3" = "commit" ] && {{ "$REAL_GIT" "$@"; sleep {SLOWER_THAN_THE_TIMEOUT_SECONDS}; exit; }}')
    head_before = head_sha(project, git_environ)

    stopped = run_owner_comment(project, {**git_environ, **GIT_TIMEOUT_ONE_SECOND}, QUESTION_ID, COMMENT, path_first=shim)

    assert (stopped.result.exit_code, stopped.status, stopped.answer["refusal"]) == (1, "refused", "other"), stopped
    assert all(named in stopped.reason for named in ("timed out", "the comment may be written", "read the record's history")), stopped.reason
    assert head_sha(project, git_environ) != head_before
    assert [entry["text"] for entry in thread_entries(project, QUESTION_ID)] == [COMMENT]


def test_pane_log__when_the_owner_commented__then_the_commit_is_a_control_plane_write_and_not_flagged(project, git_environ):
    before = head_sha(project, git_environ)
    assert run_owner_comment(project, git_environ, FEATURE_ID, COMMENT).status == "written"

    listed = run_harness(project, git_environ, ["pane-log", "--since", before, "--json"])

    answer = json.loads(listed.stdout)
    assert ([(commit["sha"], commit["records"]) for commit in answer["commits"]], answer["flagged"]) == ([(head_sha(project, git_environ), [FEATURE_ID])], []), listed


def test_digest__when_the_owner_commented__then_the_owner_records_table_has_a_row_for_it(project, git_environ):
    assert run_owner_comment(project, git_environ, FEATURE_ID, COMMENT).status == "written"
    sha = head_sha(project, git_environ)

    rows = [row for row in owner_records_rows(project, git_environ) if row[0] == FEATURE_ID]

    assert [(row[1], row[2], row[4]) for row in rows] == [("comment", "control-pane", sha[:SHORT_SHA_LENGTH])], rows
    assert "Start with the command line" in rows[0][3]
