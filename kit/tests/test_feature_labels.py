"""Labels and severity on a feature, set and read through `harness feature`, `harness labels` and `harness status`.

Each rule is entered by the CLI in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kit.tests.roadmap_runs import (
    ITERATION, MODULE, OTHER_MODULE, decision_file, feature, feature_of, harness_project, memory_commit_count, memory_files,
    question_file, roadmap, roadmap_path, roadmap_text, run_harness, run_writing_nothing,
)

FEATURE_CALL = ["feature", MODULE, "BIL-001"]
ADDED_BOTTOM_LINE = "Credit notes get their own export."
ADD_NEXT_CALL = [
    "feature", MODULE, "next", "--add", "--iteration", ITERATION, "--title", "Export credit notes", "--why", "the next slice",
    "--bottom-line", ADDED_BOTTOM_LINE,
]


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
        pytest.param([*FEATURE_CALL, "--label", "Ünïcode"], ["Ünïcode", "--label", "use unicode"], id="accented letters"),
        pytest.param([*FEATURE_CALL, "--label", "lead-"], ["lead-", "--label"], id="trailing hyphen"),
        pytest.param([*FEATURE_CALL, "--label", "a--b"], ["a--b", "--label"], id="doubled hyphen"),
        pytest.param([*FEATURE_CALL, "--label", ""], ["--label", "use lower-case letters, digits and hyphens"], id="empty"),
        pytest.param([*FEATURE_CALL, "--label", "ui", "--label", "ui"], ["ui", "--label", "give it once"], id="given twice"),
        pytest.param(
            [*FEATURE_CALL, "--label", "ui", "--remove-label", "ui"], ["ui", "--label", "--remove-label", "keep it in one of them"], id="added and removed"
        ),
        pytest.param([*ADD_NEXT_CALL, "--label", "Control"], ["Control", "--label"], id="upper case with --add"),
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
        pytest.param([*FEATURE_CALL, "--brief", "none"], id="no brief cleared"),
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

    severity_set = run_harness(project, git_environ, [*FEATURE_CALL, "--severity", "major"])
    assert severity_set.exit_code == 0, severity_set
    rated = feature_of(project, "BIL-001")
    priority_set = run_harness(project, git_environ, [*FEATURE_CALL, "--priority", "5"])
    assert priority_set.exit_code == 0, priority_set
    reprioritised = feature_of(project, "BIL-001")

    assert rated == {**bare, "severity": "major"}
    assert reprioritised == {**bare, "severity": "major", "priority": 5}


@pytest.mark.parametrize(
    ("flags", "optional_fields"),
    [
        pytest.param(["--label", "csv", "--severity", "minor"], {"labels": ["csv"], "severity": "minor"}, id="labels and severity"),
        pytest.param(["--severity", "none"], {}, id="severity none"),
    ],
)
def test_feature_add__when_the_flags_set_labels_and_severity__then_the_new_feature_holds_exactly_what_they_set(
    project, git_environ, flags, optional_fields
):
    added = run_harness(project, git_environ, [*ADD_NEXT_CALL, *flags])

    assert (added.exit_code, added.stdout.strip()) == (0, "BIL-003"), added
    assert feature_of(project, "BIL-003") == feature("BIL-003", priority=3, title="Export credit notes", bottom_line=ADDED_BOTTOM_LINE, **optional_fields)


def test_feature_add__when_a_label_is_to_be_removed__then_it_is_refused_and_nothing_is_written(project, git_environ):
    refused = run_writing_nothing(project, git_environ, [*ADD_NEXT_CALL, "--remove-label", "csv"])

    assert refused.exit_code == 1, refused
    assert "--remove-label" in refused.stderr, refused.stderr


@pytest.mark.parametrize(
    "cli_only_flags",
    [
        pytest.param(["--label", "ui"], id="label"),
        pytest.param(["--remove-label", "csv"], id="remove label"),
        pytest.param(["--severity", "minor"], id="severity"),
        pytest.param(["--brief", "briefs.md"], id="brief"),
        pytest.param(["--bottom-line", "Ships the export first."], id="bottom line"),
    ],
)
def test_feature_change__when_a_cli_only_flag_comes_with_a_decision__then_it_is_refused_and_nothing_is_written(
    project, git_environ, cli_only_flags
):
    refused = run_writing_nothing(project, git_environ, [*FEATURE_CALL, *cli_only_flags, "--decision", "D-T-0001", "--why", "label it"])

    assert refused.exit_code == 1, refused
    assert "one change at a time" in refused.stderr, refused.stderr


# Added to the shared memory; the counts below are written by hand from both.
LISTING_FILES = {
    f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([
        feature("BIL-001", labels=["control-plane", "oauth2"]), feature("BIL-002", priority=2, labels=["control-plane"]),
        feature("BIL-003", priority=3),
    ])),
    "inbox/helm/Q-billing-0002.md": question_file("Q-billing-0002", MODULE, "control-plane, owner-only"),
    "inbox/helm/Q-ops-0001.md": question_file("Q-ops-0001", OTHER_MODULE, "owner-only"),
    "decisions/D-T-0002.md": decision_file("D-T-0002", f"{MODULE}, {OTHER_MODULE}", "zone:security, control-plane", "Invoices are numbered per year"),
    "decisions/D-T-0003.md": decision_file("D-T-0003", OTHER_MODULE, "release", "Releases go out on Tuesdays"),
}
UNLABELLED_FILES = {f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([feature("BIL-001")]))}
OTHER_ROADMAP_FILE = f"modules/{OTHER_MODULE}/roadmap.json"
# The ops roadmap beside an entry that is no feature.
STRAY_ENTRY_FILES = memory_files({
    OTHER_ROADMAP_FILE: roadmap_text(roadmap([feature("OPS-001", labels=["control-plane", "release"]), "stray"], OTHER_MODULE, "OPS")),
})
BROKEN_OTHER_ROADMAP_FILES = memory_files({OTHER_ROADMAP_FILE: "{not json"})
NOT_AN_OBJECT_OTHER_ROADMAP_FILES = memory_files({OTHER_ROADMAP_FILE: "[]\n"})
# Ten features carry control-plane and nine of them oauth2, so the counts differ in width.
TWO_DIGIT_COUNT_FILES = {
    f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([
        feature(f"BIL-{number:03d}", labels=["control-plane", "oauth2"] if number > 1 else ["control-plane"]) for number in range(1, 11)
    ])),
}


# `skipped` names the roadmaps the listing could not read, each of which gets one line on stderr.
@pytest.mark.parametrize(
    ("files", "arguments", "listing", "skipped"),
    [
        pytest.param(
            memory_files(LISTING_FILES), ["labels"],
            "5  control-plane\n3  owner-only\n2  release\n2  zone:security\n1  oauth2\n", [], id="the whole memory",
        ),
        pytest.param(
            memory_files(LISTING_FILES), ["labels", MODULE], "4  control-plane\n2  owner-only\n2  zone:security\n1  oauth2\n", [],
            id="one module",
        ),
        pytest.param(UNLABELLED_FILES, ["labels"], "no labels or tags in use.\n", [], id="nothing in use"),
        pytest.param(TWO_DIGIT_COUNT_FILES, ["labels"], "10  control-plane\n 9  oauth2\n", [], id="counts right-aligned"),
        pytest.param(
            STRAY_ENTRY_FILES, ["labels"], "1  control-plane\n1  owner-only\n1  release\n1  zone:security\n", [],
            id="a roadmap with an entry that is no feature",
        ),
        pytest.param(
            BROKEN_OTHER_ROADMAP_FILES, ["labels"], "1  owner-only\n1  zone:security\n", [OTHER_ROADMAP_FILE],
            id="a roadmap that is not valid JSON",
        ),
        pytest.param(
            NOT_AN_OBJECT_OTHER_ROADMAP_FILES, ["labels"], "1  owner-only\n1  zone:security\n", [OTHER_ROADMAP_FILE],
            id="a roadmap that is not a JSON object",
        ),
    ],
)
def test_labels__when_scoped_to_the_memory_or_a_module__then_it_prints_every_word_in_use_within_its_scope_with_the_records_carrying_it(
    tmp_path, git_environ, files, arguments, listing, skipped
):
    project = harness_project(tmp_path, git_environ, files)

    printed = run_harness(project, git_environ, arguments)

    assert (printed.exit_code, printed.stdout) == (0, listing), printed
    assert printed.stderr.count("\n") == len(skipped), printed.stderr
    assert all(roadmap_file in printed.stderr for roadmap_file in skipped), printed.stderr


def test_labels__when_the_named_module_has_a_roadmap_that_is_not_valid_json__then_it_is_refused_naming_the_file(
    tmp_path, git_environ
):
    project = harness_project(tmp_path, git_environ, memory_files({f"modules/{MODULE}/roadmap.json": "{not json"}))

    refused = run_harness(project, git_environ, ["labels", MODULE])

    assert (refused.exit_code, refused.stdout) == (1, ""), refused
    assert all(named in refused.stderr for named in (f"modules/{MODULE}/roadmap.json", "not valid JSON")), refused.stderr


# The shared memory has control-plane on a feature of another module and zone:security on a question.
@pytest.mark.parametrize(
    ("call", "feature_id", "label", "word_in_use", "printed"),
    [
        pytest.param(FEATURE_CALL, "BIL-001", "control-plone", "control-plane", "BIL-001: labels [] → [control-plone]", id="one letter changed"),
        pytest.param(FEATURE_CALL, "BIL-001", "control-planes", "control-plane", "BIL-001: labels [] → [control-planes]", id="one letter added"),
        pytest.param(FEATURE_CALL, "BIL-001", "control-plan", "control-plane", "BIL-001: labels [] → [control-plan]", id="one letter dropped"),
        pytest.param(FEATURE_CALL, "BIL-001", "contro-lplane", "control-plane", "BIL-001: labels [] → [contro-lplane]", id="hyphen in another place"),
        pytest.param(FEATURE_CALL, "BIL-001", "zone-securty", "zone:security", "BIL-001: labels [] → [zone-securty]", id="colon of a tag ignored and one letter dropped"),
        pytest.param(ADD_NEXT_CALL, "BIL-003", "control-pane", "control-plane", "BIL-003", id="added with next"),
    ],
)
def test_feature_label__when_it_is_close_to_a_word_in_use__then_it_is_written_and_one_line_names_that_word_and_the_feature(
    project, git_environ, call, feature_id, label, word_in_use, printed
):
    written = run_harness(project, git_environ, [*call, "--label", label])

    assert (written.exit_code, written.stdout.strip()) == (0, printed), written
    assert feature_of(project, feature_id)["labels"] == [label]
    warning = written.stderr.strip().splitlines()
    assert len(warning) == 1, written.stderr
    assert all(named in warning[0] for named in (label, word_in_use, feature_id)), warning[0]


# `held` is what BIL-001 carries before the call; a word the call removes is no longer in use once it is written.
@pytest.mark.parametrize(
    ("held", "flags", "labels_after"),
    [
        pytest.param([], ["--label", "control-plane"], ["control-plane"], id="exact reuse"),
        pytest.param([], ["--label", "contrl-plan"], ["contrl-plan"], id="two edits away"),
        pytest.param(["releases"], ["--label", "release"], ["releases", "release"], id="reuse beside another word in use"),
        pytest.param(["cache"], ["--label", "caches", "--remove-label", "cache"], ["caches"], id="beside a word the same call removes"),
    ],
)
def test_feature_label__when_it_is_a_word_in_use_or_far_from_every_word_in_use__then_it_is_written_with_no_warning(
    project, git_environ, held, flags, labels_after
):
    if held:
        held_on_feature = run_harness(project, git_environ, [*FEATURE_CALL, *[word for label in held for word in ("--label", label)]])
        assert held_on_feature.exit_code == 0, held_on_feature

    written = run_harness(project, git_environ, [*FEATURE_CALL, *flags])

    assert (written.exit_code, written.stderr) == (0, ""), written
    assert feature_of(project, "BIL-001")["labels"] == labels_after


def test_status__when_features_carry_optional_fields__then_each_features_row_shows_labels_and_severity(tmp_path, git_environ):
    features = [
        feature("BIL-001", labels=["control-plane", "oauth2"], severity="major", brief="modules/billing/domain/briefs.md#BIL-001"),
        feature("BIL-002", priority=2),
    ]
    project = harness_project(tmp_path, git_environ, memory_files({f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap(features))}))

    shown = run_harness(project, git_environ, ["status", MODULE])

    header = "| Feature | Iteration | Status | Priority | Severity | Labels | Review | Title |"
    assert shown.exit_code == 0, shown
    lines = shown.stdout.splitlines()
    assert header in lines, shown.stdout
    assert lines[lines.index(header) + 1 :][:3] == [
        "|---|---|---|---|---|---|---|---|",
        "| BIL-001 | I1 | pending | 1 | major | control-plane, oauth2 | false | Title of BIL-001 |",
        "| BIL-002 | I1 | pending | 2 |  |  | false | Title of BIL-002 |",
    ]
