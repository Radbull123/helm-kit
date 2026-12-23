"""A record file or a roadmap.json the harness cannot read stops the command, naming the file, instead of a traceback.

Each rule is entered by its own command in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import (
    MEMORY_FOLDER, MODULE, OWNER, HarnessRun, feature, harness_project, memory_files, ran, roadmap, roadmap_path, roadmap_text, run_harness,
    run_writing_nothing,
)

UNREADABLE_DECISION = "decisions/D-T-0009.md"
UNREADABLE_QUESTION = f"inbox/helm/Q-{MODULE}-0009.md"
NOT_UTF_8_RECORD = b"---\nstatus: open\n---\n# Invoices \xff\xfe\n"
UNCLOSED_FRONT_MATTER = b"---\nid: Q-billing-0009\nstatus: open\n# Q-billing-0009 \xc2\xb7 Which year starts the count?\n"
UNCLOSED_QUOTED_VALUE = b'---\nid: D-T-0009\nstatus: "active\n---\n# D-T-0009 \xc2\xb7 Invoices are monthly\n'
DECIDE_CALL = [
    "decide", MODULE, "--decided-by", OWNER, "--category", "product", "--statement", "Invoices are sent monthly.",
    "--source", "Helm chat", "--why", "the owner decided it", "--bottom-line", "Invoices are sent monthly.",
]
TRACEBACK = "Traceback"
NOT_AN_OBJECT = "[]\n"
ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"
NOT_AN_OBJECT_PROBLEM = f"PROBLEM module {MODULE}: {ROADMAP_FILE} is not a JSON object"
MIGRATION_MARKER = "archive/.migrated"
DOCTOR_LAST_LINE_END = "problem(s)"
DIGEST_FILE = "digest/2026-01-05.md"
NOT_UTF_8_DIGEST = b"# Digest \xff\xfe\n"
FEATURE_NOT_AN_OBJECT = roadmap_text(roadmap(["BIL-001"]))
# A conversation folder of a record the memory does not hold: a problem of a check that runs after the damaged files are read.
ORPHAN_CONVERSATION = "conversations/Q-billing-0009/20260105T000000Z.md"
ORPHAN_PROBLEM = "PROBLEM conversations/Q-billing-0009/ holds conversations"


def run_progress(project: Path, environ: Mapping[str, str], arguments: list[str]) -> CommandResult:
    return ToolRunner(environ).run([sys.executable, "-S", str(project / "harness/bin/harness_progress.py"), *arguments], cwd=project)


@pytest.mark.parametrize(
    ("record_file", "content", "arguments", "run"),
    [
        pytest.param(UNREADABLE_DECISION, NOT_UTF_8_RECORD, ["status", MODULE], run_harness, id="status, a record not in UTF-8"),
        pytest.param(UNREADABLE_QUESTION, UNCLOSED_FRONT_MATTER, ["brief", MODULE], run_harness, id="brief, front matter never closed"),
        pytest.param(UNREADABLE_DECISION, UNCLOSED_QUOTED_VALUE, DECIDE_CALL, run_harness, id="decide, a quoted value never closed"),
        pytest.param(UNREADABLE_QUESTION, NOT_UTF_8_RECORD, [MODULE, "BIL-001"], run_progress, id="progress, a record not in UTF-8"),
    ],
)
def test_listing_command__when_a_record_file_cannot_be_read__then_it_is_refused_naming_the_file_and_nothing_is_written(
    tmp_path, git_environ, record_file, content, arguments, run: HarnessRun
):
    project = harness_project(tmp_path, git_environ, memory_files())
    (project / MEMORY_FOLDER / record_file).write_bytes(content)

    refused = run_writing_nothing(project, git_environ, arguments, run=run)

    assert (refused.exit_code, refused.stdout) == (1, ""), refused
    assert all(named in refused.stderr for named in (record_file, "fix it by hand")), refused.stderr
    assert TRACEBACK not in refused.stderr, refused.stderr


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param(["status", MODULE], id="status"),
        pytest.param(["feature", MODULE, "BIL-001", "--label", "csv"], id="feature write"),
    ],
)
def test_module_command__when_its_roadmap_is_json_but_not_an_object__then_it_is_refused_naming_the_file(tmp_path, git_environ, arguments):
    project = harness_project(tmp_path, git_environ, memory_files({ROADMAP_FILE: NOT_AN_OBJECT}))

    refused = run_writing_nothing(project, git_environ, arguments)

    assert (refused.exit_code, refused.stdout) == (1, ""), refused
    assert all(named in refused.stderr for named in (ROADMAP_FILE, "not a JSON object")), refused.stderr
    assert TRACEBACK not in refused.stderr, refused.stderr


def test_doctor__when_the_current_roadmap_is_json_but_not_an_object__then_it_reports_a_problem_naming_the_file(tmp_path, git_environ):
    project = harness_project(tmp_path, git_environ, memory_files({ROADMAP_FILE: NOT_AN_OBJECT}))

    checked = run_harness(project, git_environ, ["doctor"])

    assert checked.exit_code == 1, checked
    assert any(line.startswith(NOT_AN_OBJECT_PROBLEM) for line in checked.stdout.splitlines()), checked.stdout
    assert TRACEBACK not in checked.stderr, checked.stderr


@pytest.mark.parametrize(
    ("damaged_file", "damage", "problem_start"),
    [
        pytest.param(DIGEST_FILE, lambda file: file.write_bytes(NOT_UTF_8_DIGEST), f"PROBLEM {DIGEST_FILE}: ", id="a digest not in UTF-8"),
        pytest.param(DIGEST_FILE, lambda file: file.symlink_to("gone.md"), f"PROBLEM {DIGEST_FILE}: ", id="a digest that cannot be opened"),
        pytest.param(
            ROADMAP_FILE, lambda file: file.write_text(FEATURE_NOT_AN_OBJECT), f"PROBLEM module {MODULE}: {ROADMAP_FILE} ",
            id="a roadmap feature that is not an object",
        ),
    ],
)
def test_doctor__when_a_file_it_reads_is_damaged__then_it_names_the_file_and_still_reports_other_problems(
    tmp_path, git_environ, damaged_file, damage, problem_start
):
    project = harness_project(tmp_path, git_environ, memory_files({ORPHAN_CONVERSATION: "a turn\n"}))
    damaged = project / MEMORY_FOLDER / damaged_file
    damaged.parent.mkdir(exist_ok=True)
    damage(damaged)

    checked = run_harness(project, git_environ, ["doctor"])

    assert checked.exit_code == 1, checked
    assert TRACEBACK not in checked.stderr, checked.stderr
    for expected_start in (problem_start, ORPHAN_PROBLEM):
        assert any(line.startswith(expected_start) for line in checked.stdout.splitlines()), checked.stdout


def commit_roadmap_then_fix_by_hand(project: Path, environ: Mapping[str, str], committed: str) -> None:
    """HEAD holds `committed` as the roadmap.json; the file has since been put back by hand, uncommitted."""
    fixed = roadmap_path(project).read_text()
    roadmap_path(project).write_text(committed)
    git_lines(project / MEMORY_FOLDER, environ, "commit", "--quiet", "--all", "-m", "a roadmap the harness cannot use")
    roadmap_path(project).write_text(fixed)


def test_doctor__when_a_committed_roadmap_revision_is_not_an_object__then_it_skips_it_and_runs_to_its_end(tmp_path, git_environ):
    # The first commit adds the migration marker; a done feature makes doctor read every roadmap revision committed since.
    migrated = roadmap_text(roadmap([feature("BIL-001", status="done")]))
    project = harness_project(tmp_path, git_environ, memory_files({ROADMAP_FILE: migrated, MIGRATION_MARKER: ""}))
    commit_roadmap_then_fix_by_hand(project, git_environ, NOT_AN_OBJECT)

    checked = run_harness(project, git_environ, ["doctor"])

    assert checked.stdout.rstrip().endswith(DOCTOR_LAST_LINE_END), checked
    assert TRACEBACK not in checked.stderr, checked.stderr


def test_doctor__when_a_committed_revision_holds_a_feature_that_is_not_an_object__then_the_other_features_are_still_judged_by_it(
    tmp_path, git_environ
):
    # BIL-001 was migrated as done and was pending in a later revision, so it is judged by the current rules.
    migrated = roadmap_text(roadmap([feature("BIL-001", status="done")]))
    project = harness_project(tmp_path, git_environ, memory_files({ROADMAP_FILE: migrated, MIGRATION_MARKER: ""}))
    commit_roadmap_then_fix_by_hand(project, git_environ, roadmap_text(roadmap([feature("BIL-001"), "BIL-009"])))

    checked = run_harness(project, git_environ, ["doctor"])

    judged = f"PROBLEM module {MODULE}: feature BIL-001 is done but"
    assert any(line.startswith(judged) for line in checked.stdout.splitlines()), checked.stdout


def test_feature_write__when_the_committed_roadmap_is_not_an_object__then_it_is_refused_as_a_hand_edit_of_the_whole_file(tmp_path, git_environ):
    project = harness_project(tmp_path, git_environ, memory_files())
    commit_roadmap_then_fix_by_hand(project, git_environ, NOT_AN_OBJECT)

    refused = run_writing_nothing(project, git_environ, ["feature", MODULE, "BIL-001", "--label", "csv"])

    assert (refused.exit_code, refused.stdout) == (1, ""), refused
    assert all(named in refused.stderr for named in (ROADMAP_FILE, "(the whole file)")), refused.stderr
    assert TRACEBACK not in refused.stderr, refused.stderr


# Red when a question that `Memory.question` refuses stops the list of Helm's settled phase answers, which the digest reads.
def test_digest_build__when_the_archived_question_of_a_settled_answer_cannot_be_read__then_the_day_is_still_built(tmp_path, git_environ):
    project = harness_project(tmp_path, git_environ, memory_files({
        "outbox/helm/Q-helm-0001.answered.md": "---\nquestion: Q-helm-0001\ndecision: D-T-0001\nanswered_by: helm\n---\nYes.\n",
        "inbox/helm/archive/Q-helm-0001.md": UNCLOSED_FRONT_MATTER.decode(),
    }))

    ran(project, git_environ, "digest", "build")

    assert len(list((project / MEMORY_FOLDER / "digest").glob("*.md"))) == 1


# Red when that list passes over any refusal but the question's: the day would drop the mark under which the owner may veto.
def test_digest_build__when_the_roadmap_behind_a_settled_answer_cannot_be_read__then_refused_naming_it(tmp_path, git_environ):
    project = harness_project(tmp_path, git_environ, memory_files({
        "outbox/helm/Q-helm-0001.answered.md": "---\nquestion: Q-helm-0001\ndecision: D-CTO-0001\nanswered_by: Billing (lead)\n---\nYes.\n",
        "inbox/helm/archive/Q-helm-0001.md": "---\nid: Q-helm-0001\nfrom: helm\nstatus: answered\nblocking: true\nfeature: HELM-001\n---\n# Q-helm-0001\n",
        "decisions/D-CTO-0001.md": "---\nid: D-CTO-0001\nstatus: pending-review\nmodules: [helm]\ndecided_by: helm\n---\n# D-CTO-0001 · Yes\n",
        "modules/helm/roadmap.json": "{not json\n",
    }))

    refused = run_writing_nothing(project, git_environ, ["digest", "build"])

    assert refused.exit_code == 1 and "modules/helm/roadmap.json is not valid JSON" in refused.stderr, refused
    assert TRACEBACK not in refused.stderr, refused.stderr
