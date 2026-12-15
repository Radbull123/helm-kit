"""A feature and a question point at their brief, a heading in the module's domain folder, through `harness feature` and
`harness ask`; `harness doctor` reports a pointer that no longer leads to one.

Each rule is entered by the CLI in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kit.tests.roadmap_runs import (
    ITERATION, MEMORY_FOLDER, MODULE, OTHER_MODULE, feature, feature_of, harness_project, memory_commit_count, memory_files,
    roadmap_path, run_harness, run_writing_nothing,
)

FEATURE_CALL = ["feature", MODULE, "BIL-001"]
ADD_NEXT_CALL = ["feature", MODULE, "next", "--add", "--iteration", ITERATION, "--title", "Export credit notes", "--why", "the next slice"]
QUESTION = "Which day does the first invoice go out?"
ASK_CALL = ["ask", MODULE, "--question", QUESTION, "--priority", "P2", "--category", "domain"]
BRIEF_FILES = {
    f"modules/{MODULE}/domain/briefs.md": '# Briefs\n\n## <a id="BIL-001"></a>Brief · Send the first invoice\nIt goes out on the first working day.\n',
    f"modules/{MODULE}/domain/other.md": "# Other notes\n",
    f"modules/{MODULE}/domain/INDEX.md": "# Billing domain\n",
    f"modules/{OTHER_MODULE}/domain/ops.md": "# Ops notes\n",
}


@pytest.fixture
def project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return harness_project(tmp_path, git_environ, memory_files(BRIEF_FILES))


def test_feature_brief__when_set_or_changed__then_the_feature_holds_the_stored_pointer_in_one_commit_each(project, git_environ):
    bare = feature_of(project, "BIL-001")
    commits_before = memory_commit_count(project, git_environ)
    calls = [
        ("briefs.md", "modules/billing/domain/briefs.md#BIL-001"),
        ("other.md", "modules/billing/domain/other.md#BIL-001"),
        ("briefs.md#BIL-001", "modules/billing/domain/briefs.md#BIL-001"),
        ("modules/billing/domain/other.md#BIL-001", "modules/billing/domain/other.md#BIL-001"),
    ]

    for call_number, (given, stored) in enumerate(calls, start=1):
        done = run_harness(project, git_environ, [*FEATURE_CALL, "--brief", given, "--why", "the brief moved"])
        assert done.exit_code == 0, done
        assert feature_of(project, "BIL-001") == {**bare, "brief": stored}
        assert memory_commit_count(project, git_environ) == commits_before + call_number


def test_feature_brief__when_none_is_given__then_the_pointer_is_taken_off_and_the_roadmap_is_as_before(project, git_environ):
    before = roadmap_path(project).read_bytes()
    set_up = run_harness(project, git_environ, [*FEATURE_CALL, "--brief", "briefs.md", "--why", "pointed"])
    assert set_up.exit_code == 0, set_up
    commits_before = memory_commit_count(project, git_environ)

    cleared = run_harness(project, git_environ, [*FEATURE_CALL, "--brief", "none", "--why", "no brief any more"])

    assert cleared.exit_code == 0, cleared
    assert memory_commit_count(project, git_environ) == commits_before + 1
    assert roadmap_path(project).read_bytes() == before


@pytest.mark.parametrize(
    ("call", "given", "record_id"),
    [
        pytest.param(FEATURE_CALL, "../ops/domain/ops.md", "BIL-001", id="a parent folder"),
        pytest.param(FEATURE_CALL, "/elsewhere/briefs.md", "BIL-001", id="an absolute path"),
        pytest.param(FEATURE_CALL, "modules/ops/domain/ops.md", "BIL-001", id="another module's domain folder"),
        pytest.param(FEATURE_CALL, "briefs.md#BIL-002", "BIL-001", id="another record's anchor"),
        pytest.param(FEATURE_CALL, "missing.md", "BIL-001", id="a file that does not exist"),
        pytest.param(FEATURE_CALL, "INDEX.md", "BIL-001", id="the domain index"),
        pytest.param(FEATURE_CALL, "None", "BIL-001", id="none in another case"),
        pytest.param(ADD_NEXT_CALL, "missing.md", "BIL-003", id="a new feature"),
        pytest.param(ADD_NEXT_CALL, "", "BIL-003", id="an empty value on a new feature"),
        pytest.param(ASK_CALL, "missing.md", "Q-billing-0002", id="a new question"),
    ],
)
def test_brief__when_it_names_no_file_of_the_records_domain_folder_or_another_anchor__then_it_is_refused_naming_it_and_nothing_is_written(
    project, git_environ, call, given, record_id
):
    refused = run_writing_nothing(project, git_environ, [*call, "--brief", given])

    assert refused.exit_code == 1, refused
    assert all(named in refused.stderr for named in (given, f"modules/{MODULE}/domain/", record_id)), refused.stderr


@pytest.mark.parametrize(
    ("given", "optional_fields"),
    [
        pytest.param("briefs.md", {"brief": "modules/billing/domain/briefs.md#BIL-003"}, id="a file"),
        pytest.param("none", {}, id="none"),
    ],
)
def test_feature_add__when_a_brief_is_given__then_the_new_feature_holds_the_pointer_at_its_assigned_id(
    project, git_environ, given, optional_fields
):
    added = run_harness(project, git_environ, [*ADD_NEXT_CALL, "--brief", given])

    assert (added.exit_code, added.stdout.strip()) == (0, "BIL-003"), added
    assert feature_of(project, "BIL-003") == feature("BIL-003", priority=3, title="Export credit notes", **optional_fields)


def brief_lines(question: Path) -> list[str]:
    return [line for line in question.read_text().splitlines() if line.startswith("brief:")]


def body_of(question: Path) -> str:
    return question.read_text().split("\n---\n", 1)[1]


def revise_with_brief(project: Path, git_environ: dict[str, str], given: str):
    return run_harness(project, git_environ, ["ask", MODULE, "Q-billing-0002", "--question", QUESTION, "--brief", given, "--why", "the brief moved"])


def test_ask_brief__when_a_question_is_asked__then_its_pointer_carries_the_assigned_id(project, git_environ):
    asked = run_harness(project, git_environ, [*ASK_CALL, "--brief", "briefs.md"])

    assert (asked.exit_code, asked.stdout.strip()) == (0, "Q-billing-0002"), asked
    question = project / MEMORY_FOLDER / "inbox" / "helm" / "Q-billing-0002.md"
    assert brief_lines(question) == ['brief: "modules/billing/domain/briefs.md#Q-billing-0002"']


def test_ask_brief__when_a_question_is_revised_with_the_same_text__then_its_pointer_changes_or_clears_without_reword(project, git_environ):
    run_harness(project, git_environ, [*ASK_CALL, "--brief", "briefs.md"])
    question = project / MEMORY_FOLDER / "inbox" / "helm" / "Q-billing-0002.md"
    body = body_of(question)
    commits_before = memory_commit_count(project, git_environ)
    revisions = [("other.md", ['brief: "modules/billing/domain/other.md#Q-billing-0002"']), ("none", [])]

    for revision_number, (given, stored) in enumerate(revisions, start=1):
        revised = revise_with_brief(project, git_environ, given)
        assert revised.exit_code == 0, revised
        assert brief_lines(question) == stored
        assert memory_commit_count(project, git_environ) == commits_before + revision_number

    assert body_of(question) == body
    assert "reworded_from" not in question.read_text()
