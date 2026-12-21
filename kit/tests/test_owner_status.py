"""`harness owner status`: the owner moves a feature from any status to any status in the control plane, one commit,
with no review, evidence or decision, and is refused when the status the page showed is no longer the feature's.

Each rule is entered by the real command in its own process, over a real git memory, with a proof made the way the
Control Plane makes one.
"""

from __future__ import annotations

import pytest

from kit.tests.conversation_runs import (
    FEATURE_ID,
    head_sha,
    memory_of,
    memory_tree,
    run_owner_status,
    status_project,
)
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import MODULE, feature_of, memory_commit_count

ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"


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
    assert git_lines(memory, git_environ, "show", "--name-only", "--format=", "HEAD") == [ROADMAP_FILE]
    message = git_lines(memory, git_environ, "log", "-1", "--format=%B")
    assert message[0] == f"{MODULE}: {FEATURE_ID} status — {from_status} → {to_status}"
    assert {"Channel: control-pane", "Rec-Tag: rec:none", f"Status: {from_status} → {to_status}", f"Record: {ROADMAP_FILE}#{FEATURE_ID}"} <= set(message), message


def test_owner_status__when_it_is_a_dry_run__then_it_previews_the_move_and_writes_nothing(tmp_path, git_environ):
    project = status_project(tmp_path, git_environ, "in_progress")
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    previewed = run_owner_status(project, git_environ, FEATURE_ID, "done", "in_progress", dry_run=True)

    assert (previewed.result.exit_code, previewed.status, previewed.answer.get("current_status")) == (0, "preview", "in_progress"), previewed
    shown = {name: value for name, value in previewed.answer["preview"].items() if name != "source"}
    assert shown == {"statement": f"{FEATURE_ID} in_progress → done", "answer": "", "files": [ROADMAP_FILE]}
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before
