"""The command lines the harness parser accepts today, the retired command forms it refuses, and the list of command
words it offers, each of which must have a pinned case."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kit.tests.harness_runs import (
    LAUNCHER,
    OUTCOMES,
    OWNER,
    SOURCE,
    RefusalCase,
    RunWindow,
    assert_pinned,
    assert_unchanged,
    run_harness,
    run_measured,
)
from kit.tests.test_harness_reads import READ_CASES
from kit.tests.test_harness_writes import WRITE_CASES

TESTS_FOLDER = Path(__file__).resolve().parent
WRITES = OUTCOMES / "writes"
PINS = OUTCOMES / "command_line"
LISTED_ID = re.compile(r"^- (\S+) \[", re.MULTILINE)
COMMAND_LIST = re.compile(r"\{([a-z,-]+)\}")
NEW_DECISION = "decisions/D-T-0002.md"
# Words whose pinned cases are not rows of a case table: each is pinned by the test module named.
WORDS_PINNED_ELSEWHERE = {
    "owner": "test_harness_owner",
    "pane-log": "test_harness_reads",
    "doctor": "test_harness_doctor",
    "sync-adapters": "test_harness_adapters_and_progress",
}
RETIRED_FORMS = (
    RefusalCase(
        case_id="step-mapped",
        words=("step", "invoices", "send-pdf"),
        refused_line="refused: steps became features in v1.0: invoices/send-pdf is BIL-003. Use: harness feature billing BIL-003 --status …",
    ),
    RefusalCase(
        case_id="step-unmapped",
        words=("step", "payroll", "run"),
        refused_line="refused: steps became features in modules/<module>/roadmap.json in v1.0. Use: harness feature <module> <feature-id> --status …",
    ),
    RefusalCase(
        case_id="task",
        words=("task", "invoices"),
        refused_line="refused: tasks are gone since STANDARD v1.0: an iteration lives in modules/<module>/roadmap.json; add a new iteration "
        "or feature directly (STANDARD §3), and harness evidence sets artifact_rev",
    ),
    RefusalCase(
        case_id="answer-old-form",
        words=("answer", "invoices", "send-pdf", "--answer", "Yes.", "--answered-by", OWNER),
        refused_line="refused: 'invoices' is not a question id; questions have team ids since STANDARD v1.0 (the old id is in the "
        "question's legacy_ids). Use: harness answer Q-<team>-nnnn --decision D-… --answer … --answered-by …",
    ),
)


def test_abbreviated_flag__when_a_unique_prefix_is_given__then_the_outcome_is_the_whole_flags_pin(base_project, run_environ):
    words = (
        "ask", "billing", "Q-billing-0001", "--question", "Which year starts the invoice count, calendar or fiscal?",
        "--rew", "--why", "The owner asked to name both.", "--source", SOURCE,
    )
    assert_pinned(run_harness(base_project, run_environ, words, RunWindow.opened()), WRITES / "ask-revision")


def test_equals_form__when_options_are_given_as_name_equals_value__then_the_outcome_is_the_two_word_forms_pin(base_project, run_environ):
    words = (
        "decide", "billing", "--statement=Invoices carry the shop's postal address.", f"--decided-by={OWNER}",
        "--category=domain", "--title=Invoices carry the address", "--why=The owner asked for it.",
        f"--source={SOURCE}", "--provenance=user-confirmed",
    )
    assert_pinned(run_harness(base_project, run_environ, words, RunWindow.opened()), WRITES / "decide")


def test_repeatable_value__when_it_holds_a_comma__then_it_is_kept_as_one_item(base_project, run_environ):
    words = (
        "ask", "billing", "--question", "Which formats may an invoice take?", "--priority", "P2", "--category", "product",
        "--option", "CSV, then PDF", "--option", "PDF only", "--why", "The export screen needs a list.", "--source", SOURCE,
    )
    assert_pinned(run_harness(base_project, run_environ, words, RunWindow.opened()), PINS / "repeatable-value")


def test_search_words__when_several_are_given__then_only_records_holding_every_word_are_listed(base_project, run_environ):
    outcome = run_harness(base_project, run_environ, ("search", "refunds", "invoice", "number"), RunWindow.opened(), watch_project=True)
    assert (outcome.exit_code, LISTED_ID.findall(outcome.stdout)) == (0, ["D-CTO-0001", "Q-billing-0003"])
    assert_unchanged(outcome)


def test_verdict_words__when_the_text_is_given_as_several_words__then_the_new_decision_holds_them_joined_by_single_spaces(base_project, run_environ):
    words = ("verdict", "D-CTO-0001", "no:", "export,", "then", "print", "--source", SOURCE)
    outcome = run_harness(base_project, run_environ, words, RunWindow.opened())
    assert outcome.exit_code == 0
    assert "\n## Decision\nexport, then print\n" in outcome.changed[NEW_DECISION].decode()


def test_passes_review__when_the_value_is_neither_true_nor_false__then_it_exits_2_naming_true_or_false_and_writes_nothing(base_project, run_environ):
    outcome = run_harness(base_project, run_environ, ("feature", "billing", "BIL-001", "--passes-review", "maybe"), RunWindow.opened(), watch_project=True)
    assert outcome.exit_code == 2
    assert outcome.stderr.splitlines()[-1] == "harness feature: error: argument --passes-review: use true or false"
    assert_unchanged(outcome)


@pytest.mark.parametrize("case", RETIRED_FORMS, ids=lambda case: case.case_id)
def test_retired_form__when_used__then_it_is_refused_naming_the_command_that_replaced_it(case, base_project, run_environ):
    outcome = run_harness(base_project, run_environ, case.words, RunWindow.opened(), watch_project=True)
    assert (outcome.exit_code, outcome.stdout, outcome.stderr) == (1, "", case.refused_line + "\n")
    assert_unchanged(outcome)


def test_command_words__when_harness_lists_its_commands__then_each_word_has_a_pinned_case(base_project, run_environ):
    # Started as an executable, the one case that checks the launcher's own exec bit and shebang.
    outcome = run_measured(base_project, run_environ, [str(base_project / LAUNCHER), "--help"], RunWindow.opened())
    assert outcome.exit_code == 0, outcome.stderr
    listed = COMMAND_LIST.search(outcome.stdout)
    assert listed is not None
    tabled = {case.words[0] for case in (*WRITE_CASES, *READ_CASES)}
    retired = {case.words[0] for case in RETIRED_FORMS}
    assert set(listed.group(1).split(",")) - tabled - retired - set(WORDS_PINNED_ELSEWHERE) == set()
    modules_that_do_not_exist = {word: module for word, module in WORDS_PINNED_ELSEWHERE.items() if not (TESTS_FOLDER / f"{module}.py").is_file()}
    assert modules_that_do_not_exist == {}
