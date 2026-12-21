"""What reads the owner's status write back: `harness pane-log` and the digest list it as a pane write. A commit that only
claims the pane's channel counts for nothing.

Every owner write here is made by the real `harness owner status`; a hand commit is made with git, as a person would.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from kit.tests.conversation_runs import (
    FEATURE_ID,
    SHORT_SHA_LENGTH,
    head_sha,
    memory_of,
    owner_records_rows,
    run_owner_status,
    status_project,
)
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import MODULE, roadmap_path, roadmap_text, run_harness

SECOND_FEATURE_ID = "BIL-002"
THIRD_FEATURE_ID = "BIL-003"
PANE_CHANNEL_ONLY = "Channel: control-pane"


def owner_set(project: Path, environ: Mapping[str, str], feature_id: str, to_status: str, from_status: str) -> str:
    """The owner's status write through the real command; the commit it made."""
    written = run_owner_status(project, environ, feature_id, to_status, from_status)
    assert written.status == "written", written
    return head_sha(project, environ)


def hand_commit(project: Path, environ: Mapping[str, str], feature_id: str, to_status: str, message: str) -> str:
    """A commit made by hand with git, past the CLI, that sets a feature's status in roadmap.json; the commit it made."""
    path = roadmap_path(project)
    data = json.loads(path.read_text())
    next(held for held in data["features"] if held["id"] == feature_id)["status"] = to_status
    path.write_text(roadmap_text(data))
    git_lines(memory_of(project), environ, "commit", "--quiet", "-m", message, "--", f"modules/{MODULE}/roadmap.json")
    return head_sha(project, environ)


def hand_status_commit(project: Path, environ: Mapping[str, str], feature_id: str, to_status: str, from_status: str, trailers: str) -> str:
    """A hand commit under the owner write's subject, with `trailers` claiming the pane's channel."""
    return hand_commit(project, environ, feature_id, to_status, f"{MODULE}: {feature_id} status — {from_status} → {to_status}\n\nSet by hand.\n\n{trailers}\n")


def test_pane_log__when_the_owner_set_a_status_and_hand_commits_claim_the_channel__then_only_the_owner_write_is_listed_and_the_hand_commits_are_flagged(
    tmp_path, git_environ
):
    project = status_project(tmp_path, git_environ, "pending", "pending", "pending")
    before = head_sha(project, git_environ)
    owner_write = owner_set(project, git_environ, FEATURE_ID, "done", "pending")
    untagged = hand_status_commit(project, git_environ, SECOND_FEATURE_ID, "done", "pending", PANE_CHANNEL_ONLY)
    tagged = hand_status_commit(project, git_environ, THIRD_FEATURE_ID, "done", "pending", f"{PANE_CHANNEL_ONLY}\nRec-Tag: rec:0123abcd")

    listed = run_harness(project, git_environ, ["pane-log", "--since", before, "--json"])

    assert listed.exit_code == 0, listed
    answer = json.loads(listed.stdout)
    assert [(commit["sha"], commit["rec_tag"]) for commit in answer["commits"]] == [(owner_write, "rec:none")]
    assert [commit["sha"] for commit in answer["flagged"]] == [untagged, tagged]


def test_digest__when_the_owner_set_a_status__then_the_owner_records_table_has_a_status_row_on_the_control_pane_channel(tmp_path, git_environ):
    project = status_project(tmp_path, git_environ, "in_progress")
    owner_write = owner_set(project, git_environ, FEATURE_ID, "done", "in_progress")

    rows = owner_records_rows(project, git_environ)

    assert [FEATURE_ID, "status", "control-pane", f"{MODULE}: {FEATURE_ID} status — in_progress → done", owner_write[:SHORT_SHA_LENGTH]] in rows, rows
