"""What reads the owner's status write back: `harness pane-log` and the digest list it as a pane write, and `harness doctor` and
`harness complete` count a feature it set done as done. A commit that only claims the pane's channel, or only carries a pane
write's tag, counts for nothing.

Every owner write here is made by the real `harness owner status`; a hand commit is made with git, as a person would.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from kit.tests.conversation_runs import (
    FEATURE_ID,
    SHORT_SHA_LENGTH,
    conversation_project,
    git_shim,
    head_sha,
    memory_of,
    owner_records_rows,
    run_owner_comment,
    run_owner_status,
    status_project,
    with_path_first,
)
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import FEATURE_PREFIX, ITERATION, MODULE, feature, roadmap, roadmap_path, roadmap_text, run_harness

SECOND_FEATURE_ID = f"{FEATURE_PREFIX}-002"
THIRD_FEATURE_ID = f"{FEATURE_PREFIX}-003"
FOURTH_FEATURE_ID = f"{FEATURE_PREFIX}-004"
FIFTH_FEATURE_ID = f"{FEATURE_PREFIX}-005"
PANE_CHANNEL_ONLY = "Channel: control-pane"
# a git that cannot read the roadmap's history: only `git log … -- roadmap.json` fails, every other call is the real git
FAILING_ROADMAP_LOG = 'for last; do :; done; [ "$3" = log ] && [ "$last" = roadmap.json ] && echo "fatal: the stand-in git cannot read the history" >&2 && exit 128'
LONG_PREFIX = "BILLING-INVOICE-DISPATCH-QUEUE"  # 30 characters, so ids built on it are long enough for a commit subject to be cut at 72
CUT_SUBJECT_END = "…"
PANE_TAG_ONLY = "Rec-Tag: rec:none"  # what a pane write carries, but with no channel trailer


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
    """A hand commit under the owner write's subject and with its `Status` and `Record` trailers, and with `trailers` imitating the
    rest of a pane write's: the channel, the tag, both or neither."""
    own_trailers = [f"Status: {from_status} → {to_status}", f"Record: modules/{MODULE}/roadmap.json#{feature_id}", *filter(None, [trailers])]
    return hand_commit(project, environ, feature_id, to_status, f"{MODULE}: {feature_id} status — {from_status} → {to_status}\n\nSet by hand.\n\n" + "\n".join(own_trailers) + "\n")


def test_pane_log__when_the_owner_set_a_status_and_commented_and_hand_commits_claim_the_channel__then_only_the_owners_writes_are_listed_and_the_hand_commits_are_flagged(
    tmp_path, git_environ
):
    project = status_project(tmp_path, git_environ, "pending", "pending", "pending")
    before = head_sha(project, git_environ)
    owner_write = owner_set(project, git_environ, FEATURE_ID, "done", "pending")
    assert run_owner_comment(project, git_environ, FEATURE_ID, "It shipped.").status == "written"
    owner_comment = head_sha(project, git_environ)
    untagged = hand_status_commit(project, git_environ, SECOND_FEATURE_ID, "done", "pending", PANE_CHANNEL_ONLY)
    tagged = hand_status_commit(project, git_environ, THIRD_FEATURE_ID, "done", "pending", f"{PANE_CHANNEL_ONLY}\nRec-Tag: rec:0123abcd")

    listed = run_harness(project, git_environ, ["pane-log", "--since", before, "--json"])

    assert listed.exit_code == 0, listed
    answer = json.loads(listed.stdout)
    assert [(commit["sha"], commit["rec_tag"], commit["records"]) for commit in answer["commits"]] == [
        (owner_write, "rec:none", [f"modules/{MODULE}/roadmap.json#{FEATURE_ID}"]), (owner_comment, "rec:none", [FEATURE_ID]),
    ]
    assert [commit["sha"] for commit in answer["flagged"]] == [untagged, tagged]


def test_digest__when_the_owner_set_a_status__then_the_owner_records_table_has_a_status_row_on_the_control_pane_channel(tmp_path, git_environ):
    project = status_project(tmp_path, git_environ, "in_progress")
    owner_write = owner_set(project, git_environ, FEATURE_ID, "done", "in_progress")

    rows = owner_records_rows(project, git_environ)

    assert [FEATURE_ID, "status", "control-pane", f"{MODULE}: {FEATURE_ID} status — in_progress → done", owner_write[:SHORT_SHA_LENGTH]] in rows, rows


def test_doctor__when_done_features_lack_review_and_evidence__then_only_those_the_owners_newest_status_move_did_not_set_done_are_problems(
    tmp_path, git_environ
):
    project = status_project(tmp_path, git_environ, "in_progress", "in_progress", "in_progress", "in_progress", "in_progress")
    owner_set(project, git_environ, FEATURE_ID, "done", "in_progress")
    lead_write = run_harness(project, git_environ, ["feature", MODULE, FEATURE_ID, "--priority", "2", "--why", "The lead moves it down."])
    assert lead_write.exit_code == 0, lead_write  # a later roadmap commit that is no status move leaves the owner's close standing
    hand_status_commit(project, git_environ, SECOND_FEATURE_ID, "done", "in_progress", PANE_CHANNEL_ONLY)
    owner_set(project, git_environ, THIRD_FEATURE_ID, "done", "in_progress")
    owner_set(project, git_environ, THIRD_FEATURE_ID, "in_progress", "done")
    hand_commit(project, git_environ, THIRD_FEATURE_ID, "done", "Roadmap tidied by hand.")
    owner_set(project, git_environ, FOURTH_FEATURE_ID, "done", "in_progress")
    reopened = run_harness(project, git_environ, ["feature", MODULE, FOURTH_FEATURE_ID, "--status", "in_progress", "--why", "The lead found more to do."])
    assert reopened.exit_code == 0, reopened  # the lead's status move ends the owner's close
    hand_commit(project, git_environ, FOURTH_FEATURE_ID, "done", "Roadmap tidied by hand.")
    hand_status_commit(project, git_environ, FIFTH_FEATURE_ID, "done", "in_progress", PANE_TAG_ONLY)

    checked = run_harness(project, git_environ, ["doctor"])

    assert "Traceback" not in checked.stderr, checked.stderr
    problems = [line for line in checked.stdout.splitlines() if line.startswith("PROBLEM ") and "is done but STANDARD §6.10 no longer holds" in line]
    every_feature = (FEATURE_ID, SECOND_FEATURE_ID, THIRD_FEATURE_ID, FOURTH_FEATURE_ID, FIFTH_FEATURE_ID)
    flagged = [feature_id for feature_id in every_feature if any(f"feature {feature_id} " in line for line in problems)]
    assert flagged == [SECOND_FEATURE_ID, THIRD_FEATURE_ID, FOURTH_FEATURE_ID, FIFTH_FEATURE_ID], problems


@pytest.mark.parametrize(
    ("item", "owner_set_it", "exit_code", "shown"),
    [
        pytest.param(FEATURE_ID, True, 0, "done by the owner's status write", id="the feature the owner set done"),
        pytest.param(ITERATION, True, 0, "features not done: []", id="its iteration, whose only feature the owner set done"),
        pytest.param(FEATURE_ID, False, 1, "passes_review: false", id="the feature a hand edit set done"),
        pytest.param(ITERATION, False, 1, f"features not done: ['{FEATURE_ID}']", id="its iteration, whose only feature a hand edit set done"),
    ],
)
def test_complete__when_a_feature_is_done_without_review_and_evidence__then_only_the_owners_close_counts_for_it_and_its_iteration(
    tmp_path, git_environ, item, owner_set_it, exit_code, shown
):
    project = status_project(tmp_path, git_environ, "in_progress")
    if owner_set_it:
        owner_set(project, git_environ, FEATURE_ID, "done", "in_progress")
    else:
        hand_commit(project, git_environ, FEATURE_ID, "done", "Roadmap tidied by hand.")

    completed = run_harness(project, git_environ, ["complete", MODULE, item])

    assert completed.exit_code == exit_code, completed
    assert shown in completed.stdout, completed.stdout


def test_doctor__when_git_cannot_read_the_roadmaps_history__then_the_owner_done_feature_is_a_problem_and_nothing_raises(tmp_path, git_environ):
    project = status_project(tmp_path, git_environ, "in_progress")
    owner_set(project, git_environ, FEATURE_ID, "done", "in_progress")
    shim = git_shim(tmp_path / "shim", git_environ, FAILING_ROADMAP_LOG)

    checked = run_harness(project, with_path_first(git_environ, shim), ["doctor"])

    assert "Traceback" not in checked.stderr, checked.stderr
    assert f"feature {FEATURE_ID} is done but STANDARD §6.10 no longer holds" in checked.stdout, checked.stdout


def test_doctor__when_a_long_feature_id_cuts_the_commit_subjects__then_the_owners_close_still_counts_and_a_leads_later_status_move_still_ends_it(
    tmp_path, git_environ
):
    owner_cut_id = f"{LONG_PREFIX}-00001"  # the owner's own subject, from in_progress, is cut at 72 characters
    lead_cut_id = f"{LONG_PREFIX}-0000002"  # the owner's subject, from pending, fits; a lead's `feature` subject loses the end of its status move
    features = [feature(owner_cut_id, status="in_progress"), feature(lead_cut_id, status="pending")]
    project = conversation_project(tmp_path, git_environ, {f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap(features, feature_prefix=LONG_PREFIX))})
    owner_close = owner_set(project, git_environ, owner_cut_id, "done", "in_progress")
    assert git_lines(memory_of(project), git_environ, "show", "-s", "--format=%s", owner_close)[0].endswith(CUT_SUBJECT_END)
    owner_set(project, git_environ, lead_cut_id, "done", "pending")
    reopened = run_harness(project, git_environ, ["feature", MODULE, lead_cut_id, "--status", "in_progress", "--why", "The lead found more to do."])
    assert reopened.exit_code == 0, reopened
    assert git_lines(memory_of(project), git_environ, "log", "-1", "--format=%s")[0].endswith(CUT_SUBJECT_END)
    hand_commit(project, git_environ, lead_cut_id, "done", "Roadmap tidied by hand.")

    checked = run_harness(project, git_environ, ["doctor"])

    assert "Traceback" not in checked.stderr, checked.stderr
    problems = [line for line in checked.stdout.splitlines() if line.startswith("PROBLEM ") and "is done but STANDARD §6.10 no longer holds" in line]
    assert [owner_cut_id in line for line in problems] == [False] and lead_cut_id in problems[0], problems
