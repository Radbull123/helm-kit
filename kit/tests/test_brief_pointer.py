"""A feature and a question point at their brief, a heading in the module's domain folder, through `harness feature` and
`harness ask`; `harness doctor` reports a pointer that no longer leads to one.

Each rule is entered by the CLI in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from helm_kit.runner import CommandResult

from kit.tests.roadmap_runs import (
    ITERATION, MEMORY_FOLDER, MODULE, OTHER_MODULE, feature, feature_of, harness_project, memory_commit_count, memory_files,
    question_file, roadmap, roadmap_path, roadmap_text, run_harness, run_writing_nothing,
)

FEATURE_CALL = ["feature", MODULE, "BIL-001"]
ADDED_BOTTOM_LINE = "Credit notes get their own export."
ADD_NEXT_CALL = [
    "feature", MODULE, "next", "--add", "--iteration", ITERATION, "--title", "Export credit notes", "--why", "the next slice",
    "--bottom-line", ADDED_BOTTOM_LINE,
]
QUESTION = "Which day does the first invoice go out?"
ASK_CALL = ["ask", MODULE, "--question", QUESTION, "--priority", "P2", "--category", "domain", "--bottom-line", "The team needs the first invoice day."]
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
    assert feature_of(project, "BIL-003") == feature("BIL-003", priority=3, title="Export credit notes", bottom_line=ADDED_BOTTOM_LINE, **optional_fields)


def brief_lines(question: Path) -> list[str]:
    return [line for line in question.read_text().splitlines() if line.startswith("brief:")]


def body_of(question: Path) -> str:
    return question.read_text().split("\n---\n", 1)[1]


def revise_with_brief(project: Path, git_environ: dict[str, str], given: str) -> CommandResult:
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


def pointed_memory(feature_brief: object, question_brief: str | None, domain_file: str, domain_text: str) -> dict[str, str]:
    """The shared memory with BIL-001 and Q-billing-0001 carrying the pointers given, and one domain file of billing."""
    pointed_feature = feature("BIL-001", **({} if feature_brief is NO_BRIEF else {"brief": feature_brief}))
    question = question_file("Q-billing-0001", MODULE, "owner-only")
    if question_brief is not None:
        question = question.replace("status: open\n", f'status: open\nbrief: "{question_brief}"\n')
    return memory_files({
        f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([pointed_feature, feature("BIL-002", priority=2)])),
        "inbox/helm/Q-billing-0001.md": question,
        f"modules/{MODULE}/domain/{domain_file}": domain_text,
        f"modules/{OTHER_MODULE}/domain/ops.md": '# Ops notes\n\n## <a id="BIL-001"></a>Brief · Not billing\'s\n',
    })


NO_BRIEF = object()  # a fixture value meaning "write no brief key"; None is written as a null
HEADED = '# Briefs\n\n## <a id="BIL-001"></a>Brief · Send the first invoice\nIt goes out on the first working day.\n'
FENCED = '# Fenced\n\nHow a brief is written:\n\n```markdown\n## <a id="BIL-001"></a>Brief · Example\n```\n'
LONGER_FENCE = '# Fenced\n\n````\n```\n## <a id="BIL-001"></a>Brief · Example\n````\n'
TILDE_FENCED = '# Fenced\n\n~~~\n## <a id="BIL-001"></a>Brief · Example\n~~~\n'
INFO_LINE_IN_FENCE = '# Fenced\n\n```\n```js\n## <a id="BIL-001"></a>Brief · Example\n```\n'


@pytest.mark.parametrize(
    ("files", "named", "linked"),
    [
        pytest.param(
            pointed_memory("modules/billing/domain/missing.md#BIL-001", None, "briefs.md", HEADED), ("BIL-001", "missing.md"), None,
            id="a feature's file that does not exist",
        ),
        pytest.param(
            pointed_memory("modules/billing/domain/other.md#BIL-001", None, "other.md", "# Other notes\n"),
            ("BIL-001", "other.md", '<a id="BIL-001"></a>'), None, id="a feature's anchor missing from its file",
        ),
        pytest.param(
            pointed_memory(NO_BRIEF, "modules/billing/domain/other.md#Q-billing-0001", "other.md", "# Other notes\n"),
            ("Q-billing-0001", "other.md", '<a id="Q-billing-0001"></a>'), None, id="a question's anchor missing from its file",
        ),
        pytest.param(
            pointed_memory("modules/ops/domain/briefs.md#BIL-001", None, "briefs.md", HEADED), ("BIL-001", "modules/ops/domain/briefs.md"), None,
            id="a hand-written pointer into another module",
        ),
        pytest.param(
            pointed_memory("modules/billing/domain/plain.md#BIL-001", None, "plain.md", '# Plain\n\n<a id="BIL-001"></a>It goes out on Monday.\n'),
            ("BIL-001", "plain.md", '<a id="BIL-001"></a>', "heading"), None, id="an anchor on a line that is no heading",
        ),
        pytest.param(
            pointed_memory("modules/billing/domain/fenced.md#BIL-001", None, "fenced.md", LONGER_FENCE),
            ("BIL-001", "fenced.md", '<a id="BIL-001"></a>'), None, id="an anchor after a shorter fence line inside a longer fence",
        ),
        pytest.param(
            pointed_memory("modules/billing/domain/fenced.md#BIL-001", None, "fenced.md", TILDE_FENCED),
            ("BIL-001", "fenced.md", '<a id="BIL-001"></a>'), None, id="an anchor only inside a tilde fence",
        ),
        pytest.param(
            pointed_memory("modules/billing/domain/indented.md#BIL-001", None, "indented.md", '# Indented\n\n    ## <a id="BIL-001"></a>Brief\n'),
            ("BIL-001", "indented.md", "no heading"), None, id="an anchor on a line indented four spaces",
        ),
        pytest.param(
            pointed_memory("modules/billing/domain/formfeed.md#BIL-001", None, "formfeed.md", '# Form feed\n\nintro\x0c## <a id="BIL-001"></a>Brief\n'),
            ("BIL-001", "formfeed.md", "no heading"), None, id="an anchor after a form feed on one line",
        ),
        pytest.param(
            pointed_memory("modules/billing/domain/twice.md#BIL-001", None, "twice.md", HEADED + '\n## <a id="BIL-001"></a>Brief · Again\n'),
            ("BIL-001", "twice.md", '<a id="BIL-001"></a>'), None, id="an anchor given twice in its file",
        ),
        pytest.param(
            pointed_memory("modules/billing/domain/longer.md#BIL-001", None, "longer.md", '# Longer\n\n## <a id="BIL-0010"></a>Brief · Another\n'),
            ("BIL-001", "longer.md", '<a id="BIL-001"></a>'), None, id="only an anchor whose id starts with the record's",
        ),
        pytest.param(
            pointed_memory(["modules/billing/domain/briefs.md#BIL-001"], None, "briefs.md", HEADED), ("BIL-001", "briefs.md"), None,
            id="a hand-written pointer that is no text",
        ),
        pytest.param(
            pointed_memory("modules/billing/domain/fenced.md#BIL-001", None, "fenced.md", FENCED), ("BIL-001", "fenced.md", '<a id="BIL-001"></a>'), None,
            id="an anchor only inside fenced code",
        ),
        pytest.param(
            pointed_memory("modules/billing/domain/fenced.md#BIL-001", None, "fenced.md", INFO_LINE_IN_FENCE),
            ("BIL-001", "fenced.md", '<a id="BIL-001"></a>'), None, id="an anchor after a fence line with an info string inside an open fence",
        ),
        pytest.param(
            pointed_memory("", None, "briefs.md", HEADED), ("BIL-001", '""'), None, id="a hand-written empty pointer",
        ),
        pytest.param(
            pointed_memory(NO_BRIEF, "", "briefs.md", HEADED), ("Q-billing-0001", '""'), None, id="a question's hand-written empty pointer",
        ),
        pytest.param(
            pointed_memory(None, None, "briefs.md", HEADED), ("BIL-001", "null"), None, id="a hand-written null pointer",
        ),
        pytest.param(
            pointed_memory("modules/billing/domain/linked.md#BIL-001", None, "briefs.md", HEADED), ("BIL-001", "linked.md"), "linked.md",
            id="a file that is a link out of the memory",
        ),
    ],
)
def test_doctor__when_a_pointer_does_not_resolve__then_one_problem_names_the_record_file_and_anchor(
    tmp_path, git_environ, files, named, linked
):
    project = harness_project(tmp_path, git_environ, files)
    if linked:
        outside = tmp_path / "outside.md"
        outside.write_text(HEADED)
        (project / MEMORY_FOLDER / "modules" / MODULE / "domain" / linked).symlink_to(outside)

    checked = run_harness(project, git_environ, ["doctor"])

    brief_problems = [line for line in checked.stdout.splitlines() if line.startswith("PROBLEM ") and "brief" in line]
    assert len(brief_problems) == 1, checked.stdout
    assert all(name in brief_problems[0] for name in named), brief_problems[0]


def test_doctor__when_a_pointer_resolves_or_is_absent__then_no_line_concerns_a_brief(tmp_path, git_environ):
    # A backtick run whose info string holds a backtick opens no fence, so both headings below still count.
    headed = "```js` names the language inline\n\n" + HEADED + '\n## <a id="Q-billing-0001"></a>Brief · Which year starts the count\nThe calendar year.\n'
    files = pointed_memory("modules/billing/domain/briefs.md#BIL-001", "modules/billing/domain/briefs.md#Q-billing-0001", "briefs.md", headed)
    project = harness_project(tmp_path, git_environ, files)

    checked = run_harness(project, git_environ, ["doctor"])

    assert "brief" in (project / MEMORY_FOLDER / "inbox" / "helm" / "Q-billing-0001.md").read_text()
    assert not [line for line in (checked.stdout + checked.stderr).splitlines() if "brief" in line.lower()], checked.stdout


def test_doctor__when_an_answered_questions_pointer_leads_to_no_file__then_the_fix_is_to_restore_it_not_ask_brief(tmp_path, git_environ):
    files = pointed_memory(NO_BRIEF, "modules/billing/domain/missing.md#Q-billing-0001", "briefs.md", HEADED)
    files["inbox/helm/Q-billing-0001.md"] = files["inbox/helm/Q-billing-0001.md"].replace("status: open", "status: answered")
    project = harness_project(tmp_path, git_environ, files)

    checked = run_harness(project, git_environ, ["doctor"])

    brief_problems = [line for line in checked.stdout.splitlines() if line.startswith("PROBLEM ") and "brief" in line]
    assert len(brief_problems) == 1, checked.stdout
    assert 'restore' in brief_problems[0] and '<a id="Q-billing-0001"></a>' in brief_problems[0] and "ask" not in brief_problems[0].split(";", 1)[1], brief_problems[0]
