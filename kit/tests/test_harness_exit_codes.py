"""The four exit codes of the harness command: 1 for a refusal, which writes nothing; 2 for a command line it cannot
read; 3 for a record the memory's pre-commit hook rejects, which stays written and uncommitted; and a project problem
refused before the command line is read."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict

from helm_kit.runner import ToolRunner, git_output
from kit.tests.harness_runs import (
    MEMORY_FOLDER,
    OWNER,
    PROJECT_FILE,
    RefusalCase,
    RunOutcome,
    RunWindow,
    assert_unchanged,
    install_pre_commit_hook,
    run_harness,
)
from kit.tests.owner_runs import answer_action, keyed_launch, run_owner

ROADMAP = "modules/billing/roadmap.json"
# The memory folder as a pin shows it, the project folder masked.
MASKED_MEMORY = f"<PROJECT>/{MEMORY_FOLDER}"
FEATURE_CHANGE = ("feature", "billing", "BIL-001", "--status", "in_progress", "--why", "Work on BIL-001 starts.")
FEATURE_CHANGE_PRINTS = "BIL-001: status pending → in_progress\n"
REJECTING_HOOK = "#!/bin/sh\necho 'RuleID: test-rule' >&2\nexit 1\n"
SIDE_BRANCH = "side"
UNREADABLE_PROJECT_FILE = "{not json"
PROJECT_FILE_REFUSAL = (
    "refused: this project's helm-kit settings cannot be read: ProjectSettingsError: <PROJECT>/.harness/project.json: "
    "not valid JSON (Expecting property name enclosed in double quotes: line 1 column 2 (char 1))"
)


def edit_roadmap_by_hand(project: Path) -> None:
    roadmap = project / MEMORY_FOLDER / ROADMAP
    roadmap.write_text(roadmap.read_text().replace("Title of BIL-001", "Title edited by hand"))


REFUSAL_CASES = (
    RefusalCase(
        case_id="unknown-module",
        words=("decide", "payroll", "--statement", "Pay on the first.", "--decided-by", OWNER, "--category", "money", "--why", "Payroll starts."),
        refused_line=f"refused: unknown module 'payroll' (no modules/payroll/ in {MASKED_MEMORY}); modules: billing, helm, ops",
    ),
    RefusalCase(
        case_id="claimed-twice",
        words=("claim", "Q-billing-0002", "--why", "The lead takes it again."),
        refused_line="refused: Q-billing-0002 is already claimed (inbox/helm/processing/Q-billing-0002.md); one session processes a question",
    ),
    RefusalCase(
        case_id="hand-edited-roadmap",
        words=FEATURE_CHANGE,
        prepare=edit_roadmap_by_hand,
        refused_line=(
            "refused: modules/billing/roadmap.json holds an uncommitted hand edit (BIL-001); a CLI write commits the whole "
            f"file, so the edit would land in this record's commit. Commit it with its own why (git -C {MASKED_MEMORY} "
            "commit -m … -- modules/billing/roadmap.json) or undo it, then run the command again"
        ),
    ),
    RefusalCase(
        case_id="meeting-on-qa",
        words=("qa", "billing", "Q-billing-0003", "--meeting", "dumps/standup.md#00:01:02", "--why", "The team read the answer."),
        refused_line="refused: qa writes no record envelope, so it takes no --meeting (STANDARD §5); name the meeting in --source or --why instead",
    ),
    RefusalCase(
        case_id="tuple-repr",
        words=("decide", "billing", "--statement", "Refunds are numbered.", "--decided-by", "helm", "--category", "domain", "--criteria", "bogus=true", "--why", "w"),
        refused_line=(
            "refused: criteria entry 'bogus=true' is not <flag>=true|false with a flag from ('precedent_same_scope', "
            "'no_material_difference', 'outside_forbidden_zones', 'precedent_active')"
        ),
    ),
    RefusalCase(
        case_id="unknown-record",
        words=("rectag", "Q-billing-0099"),
        refused_line="refused: unknown record 'Q-billing-0099'; rectag takes an existing Q-…, E-… or D-… id",
    ),
    RefusalCase(
        case_id="unknown-revision",
        words=("pane-log", "--since", "no-such-revision"),
        refused_line="refused: unknown revision 'no-such-revision' in the memory repo",
    ),
)


class UsageErrorCase(BaseModel):
    """A command line the parser cannot read, and the part of its error that names the argument."""

    model_config = ConfigDict(frozen=True)

    case_id: str
    words: tuple[str, ...]
    named: str


# argparse's own words: each case asserts only the part that names the argument, since the usage text is the library's.
USAGE_ERRORS = (
    UsageErrorCase(case_id="digest-no-action", words=("digest",), named="harness digest: error: the following arguments are required: digest_action"),
    UsageErrorCase(
        case_id="invalid-choice",
        words=("ask", "billing", "--question", "Which year?", "--priority", "P9"),
        named="harness ask: error: argument --priority: invalid choice: 'P9'",
    ),
    UsageErrorCase(
        case_id="missing-required",
        words=("ask", "billing", "--priority", "P1"),
        named="harness ask: error: the following arguments are required: --question",
    ),
    UsageErrorCase(case_id="no-command", words=(), named="harness: error: the following arguments are required: command"),
    UsageErrorCase(case_id="unknown-flag", words=("status", "billing", "--bogus"), named="harness: error: unrecognized arguments: --bogus"),
)


class ProjectProblemCase(BaseModel):
    """One way in past a broken project file, and what that way prints."""

    model_config = ConfigDict(frozen=True)

    case_id: str
    run: Callable[[Path, dict[str, str], RunWindow], RunOutcome]
    stdout: str
    stderr: str


def harness_words(*words: str) -> Callable[[Path, dict[str, str], RunWindow], RunOutcome]:
    def run(project: Path, environ: dict[str, str], window: RunWindow) -> RunOutcome:
        return run_harness(project, environ, words, window, watch_project=True)

    return run


def owner_answer_with_a_valid_proof(project: Path, environ: dict[str, str], window: RunWindow) -> RunOutcome:
    return run_owner(project, environ, keyed_launch(project, environ, answer_action(project)), window, watch_project=True)


# --help and an unknown word would exit 0 and 2 if the command line were read first; the owner call has its own way in.
PROJECT_PROBLEM_CASES = [
    ProjectProblemCase(case_id="help", run=harness_words("--help"), stdout="", stderr=PROJECT_FILE_REFUSAL + "\n"),
    ProjectProblemCase(case_id="unknown-word", run=harness_words("bogus"), stdout="", stderr=PROJECT_FILE_REFUSAL + "\n"),
    ProjectProblemCase(case_id="valid-command", run=harness_words("status", "billing"), stdout="", stderr=PROJECT_FILE_REFUSAL + "\n"),
    ProjectProblemCase(
        case_id="owner-answer-json",
        run=owner_answer_with_a_valid_proof,
        stdout=(
            '{"status": "refused", "records": [], "commits": [], "released": [], "answered": [], "echo": "", '
            f'"reason": "{PROJECT_FILE_REFUSAL.removeprefix("refused: ")}", "rec_tag": "", "current_rec_tag": "", "preview": null}}\n'
        ),
        stderr="",
    ),
]


@pytest.mark.parametrize("case", REFUSAL_CASES, ids=lambda case: case.case_id)
def test_refusal__when_the_command_is_refused__then_it_exits_1_with_its_refused_line_and_changes_no_memory_byte_or_commit(case, base_project, run_environ):
    window = RunWindow.opened()
    if case.prepare is not None:
        case.prepare(base_project)
    outcome = run_harness(base_project, run_environ, case.words, window, watch_project=True)
    assert (outcome.exit_code, outcome.stdout, outcome.stderr) == (1, "", case.refused_line + "\n")
    assert_unchanged(outcome)


@pytest.mark.parametrize("case", USAGE_ERRORS, ids=lambda case: case.case_id)
def test_usage_error__when_the_command_line_does_not_parse__then_it_exits_2_naming_the_argument_and_writes_nothing(case, base_project, run_environ):
    outcome = run_harness(base_project, run_environ, case.words, RunWindow.opened(), watch_project=True)
    assert (outcome.exit_code, outcome.stdout) == (2, "")
    assert case.named in outcome.stderr.splitlines()[-1]
    assert_unchanged(outcome)


def test_commit__when_the_memory_pre_commit_hook_rejects_it__then_it_exits_3_leaving_the_record_written_and_uncommitted(base_project, run_environ):
    install_pre_commit_hook(base_project, REJECTING_HOOK)
    outcome = run_harness(base_project, run_environ, FEATURE_CHANGE, RunWindow.opened())
    record = f"{MASKED_MEMORY}/{ROADMAP}"
    assert (outcome.exit_code, outcome.stdout) == (3, FEATURE_CHANGE_PRINTS)
    assert outcome.stderr == (
        f"harness: error: record BIL-001 is written at {record} but NOT committed: the pre-commit hook refused the commit "
        f"(hook rule id: test-rule): RuleID: test-rule; the commit hook rejected it; the record may contain a secret: {record}. "
        "Do not rerun this command (that makes a second record); remove the flagged text from the file and commit it, or ask the lead.\n"
    )
    assert (sorted(outcome.changed), outcome.commits) == ([ROADMAP], [])
    assert ToolRunner(run_environ).run(["git", "status", "--porcelain"], cwd=base_project / MEMORY_FOLDER).stdout == f" M {ROADMAP}\n"


def test_commit__when_the_memory_is_not_on_main__then_it_warns_and_exits_0_leaving_the_record_uncommitted(base_project, run_environ):
    git_output(ToolRunner(run_environ), base_project / MEMORY_FOLDER, "checkout", "--quiet", "-b", SIDE_BRANCH)
    outcome = run_harness(base_project, run_environ, FEATURE_CHANGE, RunWindow.opened())
    assert (outcome.exit_code, outcome.stdout) == (0, FEATURE_CHANGE_PRINTS)
    assert outcome.stderr == f"harness: warning: record BIL-001 written but not committed: {MASKED_MEMORY} is on {SIDE_BRANCH}, not main\n"
    assert (sorted(outcome.changed), outcome.commits) == ([ROADMAP], [])


@pytest.mark.parametrize("case", PROJECT_PROBLEM_CASES, ids=lambda case: case.case_id)
def test_project_problem__when_the_project_file_cannot_be_read__then_any_command_line_is_refused_before_it_is_parsed(case, base_project, run_environ):
    (base_project / PROJECT_FILE).write_text(UNREADABLE_PROJECT_FILE)
    outcome = case.run(base_project, run_environ, RunWindow.opened())
    assert (outcome.exit_code, outcome.stdout, outcome.stderr) == (1, case.stdout, case.stderr)
    assert_unchanged(outcome)
