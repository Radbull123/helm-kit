"""A feature retired or brought back, and a line taken off its checklist, only under the owner's decision; a retired
feature is on no board and counts toward nothing.

Each rule is entered by the CLI in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import (
    ITERATION, MEMORY_FOLDER, MODULE, OTHER_MODULE, OWNER, decision_file, feature, harness_project, memory_commit_count,
    memory_files, roadmap, roadmap_path, roadmap_text, run_harness, run_writing_nothing,
)

ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"
DECIDED = ["--decision", "D-T-0001", "--why", "the owner decided it"]
REVIEWED = feature("BIL-002", priority=2, status="done", passes_review=True)
# Each decision fails the owner guard, or today's name check, in exactly one way.
REFUSED_DECISIONS = {
    "decisions/D-T-0002.md": decision_file("D-T-0002", MODULE, "", "BIL-001 comes back").replace(OWNER, "human:lee"),
    "decisions/D-T-0003.md": decision_file("D-T-0003", MODULE, "", "BIL-001 comes back").replace("active", "pending-review"),
    "decisions/D-T-0004.md": decision_file("D-T-0004", OTHER_MODULE, "", "BIL-001 comes back"),
    "decisions/D-T-0005.md": decision_file("D-T-0005", MODULE, "", "BIL-002 comes back"),
    "decisions/D-T-0007.md": decision_file("D-T-0007", MODULE, "", "BIL-001-retire comes back"),
    "decisions/D-T-0008.md": decision_file("D-T-0008", MODULE, "", "BIL-0010-retire comes back"),
}
# The owner's decision naming BIL-001 with a comma after it, and nowhere else.
NAMED_BEFORE_A_COMMA = {"decisions/D-T-0009.md": decision_file("D-T-0009", MODULE, "", "BIL-001, and only it, comes back")}

SENT, CREDITED, ARCHIVED = "AC-BIL-1: An invoice is sent.", "AC-BIL-2: A credit note is sent.", "AC-BIL-3: An invoice is archived."
REMOVE_CALL = ["feature", MODULE, "BIL-001", "--why", "the owner dropped it", "--remove-acceptance"]
CHECKLIST_FILES = {
    "decisions/D-T-0006.md": decision_file("D-T-0006", MODULE, "", "BIL-001 drops AC-BIL-1/3"),
    f"modules/{MODULE}/evidence/EV-billing-0001.md": "---\nid: EV-billing-0001\ncriterion: AC-BIL-1\nartifact_rev: abc1234\nresult: pass\n---\n",
}


def checklist_roadmap() -> dict:
    """BIL-001 holds AC-BIL-1 and AC-BIL-2; its iteration holds AC-BIL-1 and AC-BIL-3."""
    data = roadmap([feature("BIL-001", acceptance=[SENT, CREDITED]), REVIEWED])
    data["iterations"][0].update(acceptance=[SENT, ARCHIVED], artifact_rev="abc1234")
    return data


def project_with(tmp_path: Path, environ: dict[str, str], first: dict) -> Path:
    """billing's roadmap holding `first` beside BIL-002, done with review; D-T-0001, the owner's, names BIL-001."""
    files = {ROADMAP_FILE: roadmap_text(roadmap([first, REVIEWED])), **REFUSED_DECISIONS, **NAMED_BEFORE_A_COMMA}
    return harness_project(tmp_path, environ, memory_files(files))


@pytest.fixture
def retired_project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return project_with(tmp_path, git_environ, feature("BIL-001", status="retired"))


@pytest.fixture
def checklist_project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return harness_project(tmp_path, git_environ, memory_files({ROADMAP_FILE: roadmap_text(checklist_roadmap()), **CHECKLIST_FILES}))


@pytest.mark.parametrize(
    ("before", "after", "decision"),
    [("pending", "retired", "D-T-0001"), ("retired", "pending", "D-T-0001"), pytest.param("retired", "pending", "D-T-0009", id="named before a comma")],
)
def test_feature_status__when_moved_across_retired_under_the_owners_decision__then_only_its_status_and_decision_refs_change(
    tmp_path, git_environ, before, after, decision
):
    project = project_with(tmp_path, git_environ, feature("BIL-001", status=before))
    commits_before = memory_commit_count(project, git_environ)

    moved = run_harness(project, git_environ, ["feature", MODULE, "BIL-001", "--status", after, "--decision", decision, "--why", "the owner decided it"])

    assert moved.exit_code == 0, moved
    assert json.loads(roadmap_path(project).read_text()) == roadmap([feature("BIL-001", status=after, decision_refs=[decision]), REVIEWED])
    assert memory_commit_count(project, git_environ) == commits_before + 1
    assert f"Status: {before} → {after}" in git_lines(project / MEMORY_FOLDER, git_environ, "log", "-1", "--format=%B")  # how a status move is read whatever the subject says


@pytest.mark.parametrize(
    ("call", "named"),
    [
        pytest.param(["BIL-002", "--status", "retired"], ["--decision", "retired"], id="retired without a decision"),
        pytest.param(["BIL-001", "--status", "pending"], ["--decision", "retired"], id="brought back without a decision"),
        pytest.param(["BIL-001", "--status", "pending", "--decision", "D-T-0002"], ["D-T-0002 is not", "'s decision"], id="someone else's"),
        pytest.param(["BIL-001", "--status", "pending", "--decision", "D-T-0003"], ["D-T-0003 is pending-review", "name an active"], id="pending-review"),
        pytest.param(["BIL-001", "--status", "pending", "--decision", "D-T-0004"], ["is not a decision of module billing"], id="another module's"),
        pytest.param(["BIL-001", "--status", "pending", "--decision", "D-T-0005"], ["D-T-0005 does not name BIL-001"], id="not naming the feature"),
        pytest.param(["BIL-001", "--status", "pending", "--decision", "D-T-0007"], ["D-T-0007 does not name BIL-001"], id="the id followed by a hyphen"),
        pytest.param(["BIL-001", "--status", "pending", "--decision", "D-T-0008"], ["D-T-0008 does not name BIL-001"], id="the id followed by a digit"),
    ],
)
def test_feature_status__when_a_move_across_retired_lacks_the_owners_decision__then_it_is_refused_naming_why_and_nothing_is_written(
    retired_project, git_environ, call, named
):
    refused = run_writing_nothing(retired_project, git_environ, ["feature", MODULE, *call, "--why", "the plan changed"])

    assert refused.exit_code == 1, refused
    assert all(name in refused.stderr for name in named), refused.stderr


def test_feature_done__when_set_under_the_owners_decision_while_the_done_rule_does_not_hold__then_it_is_refused_and_nothing_is_written(
    retired_project, git_environ
):
    refused = run_writing_nothing(retired_project, git_environ, ["feature", MODULE, "BIL-001", "--status", "done", *DECIDED])

    assert refused.exit_code == 1, refused
    assert "BIL-001 is not done" in refused.stderr and "passes_review is false" in refused.stderr, refused.stderr


def test_doctor__when_a_feature_is_retired__then_it_reports_no_status_problem_for_it(retired_project, git_environ):
    checked = run_harness(retired_project, git_environ, ["doctor"])

    assert "problem(s)" in checked.stdout and "BIL-001 status" not in checked.stdout, checked.stdout


@pytest.mark.parametrize("view", ["status", "handoff"])
def test_board_view__when_a_feature_is_retired__then_it_has_no_features_row(retired_project, git_environ, view):
    shown = run_harness(retired_project, git_environ, [view, MODULE])

    assert shown.exit_code == 0, shown
    assert "| BIL-001 |" not in shown.stdout and "| BIL-002 |" in shown.stdout, shown.stdout


@pytest.mark.parametrize(("status", "exit_code", "not_done"), [("retired", 0, "[]"), ("pending", 1, "['BIL-001']")])
def test_iteration_complete__when_every_other_feature_is_done__then_a_retired_feature_does_not_hold_it_back(
    tmp_path, git_environ, status, exit_code, not_done
):
    project = project_with(tmp_path, git_environ, feature("BIL-001", status=status))

    checked = run_harness(project, git_environ, ["complete", MODULE, ITERATION])

    assert checked.exit_code == exit_code, checked
    assert f"features not done: {not_done}" in checked.stdout, checked.stdout


def test_feature_complete__when_the_feature_is_retired__then_it_is_refused_naming_the_way_back(retired_project, git_environ):
    refused = run_harness(retired_project, git_environ, ["complete", MODULE, "BIL-001"])

    assert refused.exit_code == 1, refused
    assert all(part in refused.stderr for part in ("BIL-001 is retired", "--status", "--decision")), refused.stderr


def test_feature_acceptance__when_a_line_is_removed_under_the_owners_decision__then_only_the_features_checklist_loses_it(
    checklist_project, git_environ
):
    removed = run_harness(checklist_project, git_environ, [*REMOVE_CALL, "AC-BIL-1", "--decision", "D-T-0006"])
    expected = checklist_roadmap()
    expected["features"][0].update(acceptance=[CREDITED], decision_refs=["D-T-0006"])

    assert removed.exit_code == 0, removed
    assert json.loads(roadmap_path(checklist_project).read_text()) == expected
    memory = checklist_project / MEMORY_FOLDER
    assert git_lines(memory, git_environ, "show", "--name-only", "--format=", "HEAD") == [ROADMAP_FILE]
    assert git_lines(memory, git_environ, "status", "--porcelain", "--untracked-files=no") == []
    assert "missing: ['AC-BIL-2']" in run_harness(checklist_project, git_environ, ["complete", MODULE, "BIL-001"]).stdout


@pytest.mark.parametrize(
    ("call", "named"),
    [
        pytest.param([*REMOVE_CALL, "AC-BIL-1"], ["AC-BIL-1", "--decision", "name an active"], id="no decision"),
        pytest.param([*REMOVE_CALL, "AC-BIL-2", "--decision", "D-T-0001"], ["D-T-0001 does not name AC-BIL-2"], id="the line not named"),
        pytest.param([*REMOVE_CALL, "AC-BIL-3", "--decision", "D-T-0006"], ["BIL-001 does not hold AC-BIL-3"], id="an iteration-only line"),
        pytest.param([*REMOVE_CALL, "AC-BIL-1", "--remove-acceptance", "AC-BIL-1", "--decision", "D-T-0006"], ["AC-BIL-1 is given twice"], id="given twice"),
        pytest.param(
            ["feature", MODULE, "next", "--add", "--iteration", ITERATION, "--title", "Credit notes", "--why", "the next slice",
             "--bottom-line", "Credit notes get their own export.", "--remove-acceptance", "AC-BIL-1"],
            ["acceptance to remove"], id="with --add",
        ),
    ],
)
def test_feature_acceptance__when_a_removal_cannot_be_carried_out_as_asked__then_it_is_refused_naming_why_and_nothing_is_written(
    checklist_project, git_environ, call, named
):
    refused = run_writing_nothing(checklist_project, git_environ, call)

    assert refused.exit_code == 1, refused
    assert all(name in refused.stderr for name in named), refused.stderr
