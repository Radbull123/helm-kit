"""The command lines the harness parser accepts today: each form a later slice must keep reading the same way."""

from __future__ import annotations

import re

import pytest

from kit.tests.harness_runs import OUTCOMES, OWNER, RunWindow, assert_pinned, assert_unchanged, run_harness
from kit.tests.test_harness_writes import SOURCE

WRITES = OUTCOMES / "writes"
PINS = OUTCOMES / "command_line"
LISTED_ID = re.compile(r"^- (\S+) \[", re.MULTILINE)
NEW_DECISION = "decisions/D-T-0002.md"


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
    outcome = run_harness(base_project, run_environ, ("search", "refunds", "invoice", "number"), RunWindow.opened())
    assert (outcome.exit_code, LISTED_ID.findall(outcome.stdout)) == (0, ["D-CTO-0001", "Q-billing-0003"])
    assert_unchanged(outcome)


def test_verdict_words__when_the_text_is_given_as_several_words__then_the_new_decision_holds_them_joined_by_single_spaces(base_project, run_environ):
    words = ("verdict", "D-CTO-0001", "no:", "export,", "then", "print", "--source", SOURCE)
    outcome = run_harness(base_project, run_environ, words, RunWindow.opened())
    assert outcome.exit_code == 0
    assert "\n## Decision\nexport, then print\n" in outcome.changed[NEW_DECISION].decode()


def test_passes_review__when_the_value_is_neither_true_nor_false__then_it_exits_2_naming_true_or_false_and_writes_nothing(base_project, run_environ):
    outcome = run_harness(base_project, run_environ, ("feature", "billing", "BIL-001", "--passes-review", "maybe"), RunWindow.opened())
    assert outcome.exit_code == 2
    assert outcome.stderr.splitlines()[-1] == "harness feature: error: argument --passes-review: use true or false"
    assert_unchanged(outcome)
