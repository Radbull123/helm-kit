"""`harness owner status`: the owner moves a feature from any status to any status in the control plane, one commit,
with no review, evidence or decision, and is refused when the status the page showed is no longer the feature's.

Each rule is entered by the real command in its own process, over a real git memory, with a proof made the way the
Control Plane makes one.
"""

from __future__ import annotations

import fcntl
import threading

import pytest

from kit.tests.conversation_runs import (
    FEATURE_ID,
    GIT_TIMEOUT_ONE_SECOND,
    LOCK_FILE,
    SLOWER_THAN_THE_TIMEOUT_SECONDS,
    git_shim,
    head_sha,
    memory_of,
    memory_tree,
    run_owner_status,
    status_project,
    thread_line,
    thread_path,
    thread_project,
)
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import MODULE, feature_of, memory_commit_count, roadmap_path

ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"
THREAD_FILE = thread_path(FEATURE_ID)


@pytest.mark.parametrize(
    ("from_status", "to_status"),
    [
        pytest.param("pending", "done", id="pending to done"),
        pytest.param("done", "retired", id="done to retired"),
        pytest.param("retired", "pending", id="retired to pending"),
        pytest.param("blocked", "in_progress", id="blocked to in progress"),
    ],
)
def test_owner_status__when_the_owner_moves_a_feature_from_its_status__then_one_pane_commit_sets_the_new_status_with_no_review_evidence_or_decision(
    tmp_path, git_environ, from_status, to_status
):
    project = status_project(tmp_path, git_environ, from_status)
    feature_before, commits_before = feature_of(project, FEATURE_ID), memory_commit_count(project, git_environ)

    written = run_owner_status(project, git_environ, FEATURE_ID, to_status, from_status)

    assert (written.result.exit_code, written.status, written.answer.get("refusal"), written.answer.get("current_status")) == (0, "written", "", to_status), written
    assert written.answer.get("commits") == [head_sha(project, git_environ)]
    assert feature_of(project, FEATURE_ID) == {**feature_before, "status": to_status}
    assert memory_commit_count(project, git_environ) == commits_before + 1
    memory = memory_of(project)
    assert git_lines(memory, git_environ, "show", "--name-only", "--format=", "HEAD") == [THREAD_FILE, ROADMAP_FILE]
    message = git_lines(memory, git_environ, "log", "-1", "--format=%B")
    assert message[0] == f"{MODULE}: {FEATURE_ID} status — {from_status} → {to_status}"
    assert {"Channel: control-pane", "Rec-Tag: rec:none", f"Status: {from_status} → {to_status}", f"Record: {ROADMAP_FILE}#{FEATURE_ID}"} <= set(message), message


def test_owner_status__when_it_is_a_dry_run__then_it_previews_the_move_and_writes_nothing(tmp_path, git_environ):
    project = status_project(tmp_path, git_environ, "in_progress")
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    previewed = run_owner_status(project, git_environ, FEATURE_ID, "done", "in_progress", dry_run=True)

    assert (previewed.result.exit_code, previewed.status, previewed.answer.get("current_status")) == (0, "preview", "in_progress"), previewed
    shown = {name: value for name, value in previewed.answer["preview"].items() if name != "source"}
    assert shown == {"statement": f"{FEATURE_ID} in_progress → done", "answer": "", "files": [ROADMAP_FILE, THREAD_FILE]}
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before


LOCK_SAFETY_RELEASE_SECONDS = 10  # lets go of a held lock a run that waited for it would otherwise never get, far past a preview's pace


def test_owner_status__when_it_is_a_dry_run_while_another_writer_holds_the_memory_lock__then_it_previews_without_waiting_for_the_lock(tmp_path, git_environ):
    project = status_project(tmp_path, git_environ, "in_progress")
    lock_let_go = threading.Event()
    with open(memory_of(project) / LOCK_FILE, "w") as other_writer:
        fcntl.flock(other_writer, fcntl.LOCK_EX)

        def let_go() -> None:
            lock_let_go.set()
            other_writer.close()

        release = threading.Timer(LOCK_SAFETY_RELEASE_SECONDS, let_go)
        release.start()
        try:
            previewed = run_owner_status(project, git_environ, FEATURE_ID, "done", "in_progress", dry_run=True)
        finally:
            release.cancel()

    assert (previewed.result.exit_code, previewed.status) == (0, "preview"), previewed
    assert not lock_let_go.is_set(), "the preview waited until the held lock was let go"


@pytest.mark.parametrize(
    ("status_then", "sent_before", "status_now"),
    [
        pytest.param("blocked", False, "blocked", id="someone moved it after the page loaded"),
        pytest.param("in_progress", True, "done", id="the same move sent twice"),
    ],
)
def test_owner_status__when_from_is_not_the_status_now__then_nothing_is_written_and_the_refusal_is_stale_naming_the_status_now(
    tmp_path, git_environ, status_then, sent_before, status_now
):
    project = status_project(tmp_path, git_environ, status_then)
    if sent_before:
        assert run_owner_status(project, git_environ, FEATURE_ID, "done", "in_progress").status == "written"
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    refused = run_owner_status(project, git_environ, FEATURE_ID, "done", "in_progress")

    assert (refused.result.exit_code, refused.status, refused.answer.get("refusal"), refused.answer.get("current_status")) == (1, "refused", "stale", status_now), refused
    assert all(named in refused.reason for named in (FEATURE_ID, f"is {status_now}", "not in_progress", "reload")), refused.reason
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before


FAILING_HEAD = '[ "$3 $4" = "rev-parse HEAD" ] && echo "fatal: the stand-in git cannot read HEAD" >&2 && exit 128'  # a broken memory repository


UNKNOWN_FEATURE_ID = "BIL-099"  # a feature the roadmap does not hold, so a command that read the roadmap before the proof would say so
UNREADABLE_MODE = 0o000  # a roadmap the harness's user may neither read nor write


@pytest.mark.parametrize(
    ("feature_id", "to_status", "setup", "named", "status_now"),
    [
        pytest.param(UNKNOWN_FEATURE_ID, "done", {"with_proof": False}, ("owner proof missing",), "", id="no proof, refused before the roadmap is read"),
        pytest.param(FEATURE_ID, "retired", {"signed_to_status": "done"}, ("owner proof does not match this call",), "", id="a proof signed for other words"),
        pytest.param(UNKNOWN_FEATURE_ID, "done", {}, (f"unknown feature {UNKNOWN_FEATURE_ID}",), "", id="an unknown feature"),
        pytest.param(FEATURE_ID, "in_progress", {}, ("already in_progress; nothing to change",), "in_progress", id="the status it already has"),
        pytest.param(FEATURE_ID, "finished", {}, ("--to 'finished' is not a feature status",), "", id="a word that is no status"),
        pytest.param(FEATURE_ID, "done", {"from_status": "started"}, ("--from 'started' is not a feature status",), "", id="a from word that is no status"),
        pytest.param(FEATURE_ID, "done", {"hand_edit": True}, ("holds an uncommitted hand edit", "thread.jsonl", "commit both files together"), "in_progress", id="an uncommitted hand edit in the roadmap"),
        pytest.param(FEATURE_ID, "done", {"roadmap_mode": UNREADABLE_MODE}, (ROADMAP_FILE, "Permission denied", "readable"), "", id="a roadmap the harness cannot read"),
        pytest.param(FEATURE_ID, "done", {"non_utf8": True}, (ROADMAP_FILE, "UTF-8", "fix it by hand"), "", id="a roadmap that is not UTF-8 text"),
        pytest.param(FEATURE_ID, "done", {"git_shim": FAILING_HEAD}, ("git failed before the status was written", "once git answers"), "in_progress", id="git fails before the write"),
        pytest.param(FEATURE_ID, "done", {"git_first": ["checkout", "--quiet", "-b", "scratch"]}, ("is on scratch, not main",), "in_progress", id="git refuses the commit"),
    ],
)
def test_owner_status__when_it_is_refused_for_any_other_reason__then_it_prints_one_json_line_with_the_refusal_other_and_writes_nothing(
    tmp_path, git_environ, feature_id, to_status, setup, named, status_now
):
    project = status_project(tmp_path / "memory", git_environ, "in_progress")
    if "git_first" in setup:
        git_lines(memory_of(project), git_environ, *setup["git_first"])
    if setup.get("hand_edit"):  # an uncommitted edit, which a CLI write would sweep into its own commit
        roadmap_path(project).write_text(roadmap_path(project).read_text().replace('"Invoices."', '"Invoices, edited by hand."'))
    if setup.get("non_utf8"):  # a byte no UTF-8 text holds
        roadmap_path(project).write_bytes(roadmap_path(project).read_bytes().replace(b'"Invoices."', b'"Invoices\xff."'))
    path_first = git_shim(tmp_path / "shim", git_environ, setup["git_shim"]) if "git_shim" in setup else None
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)
    mode_before = roadmap_path(project).stat().st_mode
    roadmap_path(project).chmod(setup.get("roadmap_mode", mode_before))

    try:
        refused = run_owner_status(project, git_environ, feature_id, to_status, setup.get("from_status", "in_progress"), with_proof=setup.get("with_proof", True), path_first=path_first, signed_to_status=setup.get("signed_to_status"))
    finally:
        roadmap_path(project).chmod(mode_before)

    assert len(refused.result.stdout.splitlines()) == 1, refused
    assert (refused.result.exit_code, refused.status, refused.answer.get("refusal"), refused.answer.get("current_status")) == (1, "refused", "other", status_now), refused
    assert all(phrase in refused.reason for phrase in named), refused.reason
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before


@pytest.mark.parametrize(("edited", "added"), [
    pytest.param(ROADMAP_FILE, "\n", id="the roadmap"),
    pytest.param(THREAD_FILE, thread_line(2), id="the feature's thread"),
])
def test_owner_status__when_a_file_it_writes_changes_between_its_read_and_its_write__then_it_is_refused_as_busy_and_the_other_writers_edit_stays(tmp_path, git_environ, edited, added):
    project = thread_project(tmp_path / "memory", git_environ, {THREAD_FILE: thread_line(1)})
    edited_file, other_edit, marker = memory_of(project) / edited, tmp_path / "other-edit", tmp_path / "edited"
    other_edit.write_text(added)
    # A second writer adds a line to the file the moment the command asks git for HEAD, which is between its read and its write.
    shim = git_shim(tmp_path / "shim", git_environ, f'[ "$3 $4" = "rev-parse HEAD" ] && [ ! -e "{marker}" ] && : > "{marker}" && cat "{other_edit}" >> "{edited_file}"')
    text_before, head_before = edited_file.read_text(), head_sha(project, git_environ)

    refused = run_owner_status(project, git_environ, FEATURE_ID, "done", "pending", path_first=shim)

    assert marker.exists(), "the stand-in git never saw the command ask for HEAD"
    assert (refused.result.exit_code, refused.status, refused.answer.get("refusal"), refused.answer.get("current_status")) == (1, "refused", "busy", "pending"), refused
    assert all(named in refused.reason for named in (edited, "changed while the status was being written", "try again")), refused.reason
    assert edited_file.read_text() == text_before + added
    assert feature_of(project, FEATURE_ID)["status"] == "pending"
    assert head_sha(project, git_environ) == head_before


def test_owner_status__when_git_commits_and_then_times_out__then_it_says_the_status_may_be_written_and_the_commit_stays(tmp_path, git_environ):
    project = status_project(tmp_path / "memory", git_environ, "in_progress")
    shim = git_shim(tmp_path / "shim", git_environ, f'[ "$3" = "commit" ] && {{ "$REAL_GIT" "$@"; sleep {SLOWER_THAN_THE_TIMEOUT_SECONDS}; exit; }}')
    head_before = head_sha(project, git_environ)

    stopped = run_owner_status(project, {**git_environ, **GIT_TIMEOUT_ONE_SECOND}, FEATURE_ID, "done", "in_progress", path_first=shim)

    # The status read before the write is stale once the commit may have landed, so no status is sent for the page to redraw.
    assert (stopped.result.exit_code, stopped.status, stopped.answer.get("refusal"), stopped.answer.get("current_status")) == (1, "refused", "other", ""), stopped
    assert all(named in stopped.reason for named in ("timed out", "the status may be written", "reload the page")), stopped.reason
    assert "turn" not in stopped.reason, stopped.reason  # a status has no turn to send again, and a resend of it would be refused as stale
    assert feature_of(project, FEATURE_ID)["status"] == "done"  # the commit landed and is not put back
    assert head_sha(project, git_environ) != head_before
