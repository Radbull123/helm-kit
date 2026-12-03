"""Labels and severity on a feature, set and read through `harness feature`, `harness labels` and `harness status`.

Each rule is entered by the CLI in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kit.tests.roadmap_runs import (
    MODULE, OTHER_MODULE, feature_of, harness_project, memory_commit_count, memory_files, roadmap_path, run_harness,
    run_writing_nothing,
)

FEATURE_CALL = ["feature", MODULE, "BIL-001"]


@pytest.fixture
def project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return harness_project(tmp_path, git_environ, memory_files())


def test_feature_label__when_added_and_removed_through_the_cli__then_the_labels_follow_one_commit_per_call_with_no_decision(
    project, git_environ
):
    before = roadmap_path(project).read_bytes()
    commits_before = memory_commit_count(project, git_environ)
    calls = [
        (["--label", "control-plane", "--label", "oauth2"], ["control-plane", "oauth2"]),
        (["--remove-label", "oauth2"], ["control-plane"]),
        (["--remove-label", "control-plane"], None),
    ]

    for call_number, (flags, labels_after) in enumerate(calls, start=1):
        done = run_harness(project, git_environ, [*FEATURE_CALL, *flags])
        assert done.exit_code == 0, done
        assert feature_of(project, "BIL-001").get("labels") == labels_after
        assert memory_commit_count(project, git_environ) == commits_before + call_number

    assert roadmap_path(project).read_bytes() == before


@pytest.mark.parametrize(
    ("call", "named"),
    [
        pytest.param([*FEATURE_CALL, "--label", "Control"], ["Control", "--label"], id="upper case"),
        pytest.param([*FEATURE_CALL, "--label", "two words"], ["two words", "--label", "two-words"], id="two words"),
        pytest.param([*FEATURE_CALL, "--label", "snake_case"], ["snake_case", "--label"], id="snake case"),
        pytest.param([*FEATURE_CALL, "--label", "lead-"], ["lead-", "--label"], id="trailing hyphen"),
        pytest.param([*FEATURE_CALL, "--label", "a--b"], ["a--b", "--label"], id="doubled hyphen"),
        pytest.param([*FEATURE_CALL, "--label", ""], ["--label"], id="empty"),
        pytest.param([*FEATURE_CALL, "--label", "ui", "--label", "ui"], ["ui", "--label"], id="given twice"),
        pytest.param(
            [*FEATURE_CALL, "--label", "ui", "--remove-label", "ui"], ["ui", "--label", "--remove-label"], id="added and removed"
        ),
    ],
)
def test_feature_label__when_the_request_cannot_be_applied_as_written__then_it_is_refused_naming_it_and_nothing_is_written(
    project, git_environ, call, named
):
    refused = run_writing_nothing(project, git_environ, call)

    assert refused.exit_code == 1, refused
    assert all(name in refused.stderr for name in named), refused.stderr


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(["feature", OTHER_MODULE, "OPS-001", "--label", "control-plane"], id="a carried label added"),
        pytest.param([*FEATURE_CALL, "--remove-label", "csv"], id="an absent label removed"),
        pytest.param([*FEATURE_CALL, "--severity", "none"], id="no severity cleared"),
    ],
)
def test_feature_change__when_it_changes_nothing__then_it_is_refused_and_nothing_is_written(project, git_environ, call):
    refused = run_writing_nothing(project, git_environ, call)

    assert refused.exit_code == 1, refused
    assert f"nothing to change in {call[2]}" in refused.stderr, refused.stderr


def test_feature_severity__when_set_to_each_word_and_then_to_none__then_the_feature_holds_the_word_and_none_leaves_no_key(
    project, git_environ
):
    before = roadmap_path(project).read_bytes()

    for word in ("critical", "major", "minor", "trivial"):
        done = run_harness(project, git_environ, [*FEATURE_CALL, "--severity", word])
        assert done.exit_code == 0, done
        assert feature_of(project, "BIL-001")["severity"] == word
    cleared = run_harness(project, git_environ, [*FEATURE_CALL, "--severity", "none"])

    assert cleared.exit_code == 0, cleared
    assert roadmap_path(project).read_bytes() == before


def test_feature_severity__when_the_word_is_not_one_of_the_four_or_none__then_it_is_refused_and_nothing_is_written(
    project, git_environ
):
    refused = run_writing_nothing(project, git_environ, [*FEATURE_CALL, "--severity", "urgent"])

    assert refused.exit_code == 2, refused
    assert all(word in refused.stderr for word in ("urgent", "critical", "major", "minor", "trivial", "none")), refused.stderr


def test_feature_severity__when_set_and_when_priority_is_set__then_neither_changes_the_other(project, git_environ):
    bare = feature_of(project, "BIL-001")

    assert run_harness(project, git_environ, [*FEATURE_CALL, "--severity", "major"]).exit_code == 0
    rated = feature_of(project, "BIL-001")
    assert run_harness(project, git_environ, [*FEATURE_CALL, "--priority", "5"]).exit_code == 0
    reprioritised = feature_of(project, "BIL-001")

    assert rated == {**bare, "severity": "major"}
    assert reprioritised == {**bare, "severity": "major", "priority": 5}
