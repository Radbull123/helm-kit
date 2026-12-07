"""Every harness command that only reads, run on the base memory: what it prints is pinned whole, and it changes no
memory byte and makes no commit."""

from __future__ import annotations

import pytest

from helm_kit.runner import ToolRunner, git_output
from kit.tests.harness_runs import (
    MEMORY_FOLDER,
    OUTCOMES,
    OWNER,
    SOURCE,
    HarnessCase,
    RunWindow,
    assert_pinned,
    assert_unchanged,
    run_case,
    run_harness,
)
from kit.tests.owner_runs import answer_action, keyed_launch, run_owner

PINS = OUTCOMES / "reads"
SWEEP_DAYS = 2
PANE_LOG_FORMS = {"pane-log-text": (), "pane-log-json": ("--json",)}
# A hand commit whose trailer claims the pane's channel, with neither a rec tag nor a CLI subject: pane-log flags it.
CLAIMS_THE_CHANNEL = "a hand commit\n\nIt only claims the channel.\n\nChannel: control-pane"


def read_case(**case_fields) -> HarnessCase:
    """A read case: the project is watched too, since a read must write neither memory nor project."""
    return HarnessCase(watch_project=True, **case_fields)


READ_CASES = (
    read_case(case_id="status-billing", words=("status", "billing")),
    read_case(case_id="status-helm", words=("status", "helm")),
    read_case(case_id="handoff", words=("handoff", "billing")),
    read_case(case_id="labels", words=("labels",)),
    read_case(case_id="brief", words=("brief", "billing")),
    read_case(case_id="brief-topic", words=("brief", "billing", "--topic", "refunds")),
    read_case(case_id="complete-feature-done", words=("complete", "billing", "BIL-003")),
    read_case(case_id="complete-feature-open", words=("complete", "billing", "BIL-001")),
    read_case(case_id="complete-iteration", words=("complete", "billing", "I1")),
    read_case(case_id="related-questions-record", words=("related-questions", "K-001")),
    # The sweep reads records by their own time, so its one record is written inside the case's window.
    read_case(
        case_id="related-questions-days",
        words=("related-questions", "--days", str(SWEEP_DAYS)),
        sweep_days=SWEEP_DAYS,
        setup=((
            "decide", "billing", "--statement", "The invoice count starts in the calendar year.", "--decided-by", OWNER,
            "--category", "domain", "--why", "The owner chose the calendar year.", "--source", SOURCE,
        ),),
    ),
    read_case(case_id="search", words=("search", "invoice", "number")),
    read_case(case_id="search-active-module", words=("search", "invoice", "--active", "--module", "billing")),
    read_case(case_id="rectag-question", words=("rectag", "Q-billing-0001")),
    read_case(case_id="rectag-decision", words=("rectag", "D-T-0001")),
    read_case(case_id="rectag-empty", words=("rectag", "Q-ops-0001")),
)


@pytest.mark.parametrize("case", READ_CASES, ids=lambda case: case.case_id)
def test_read_command__when_run_on_the_base_memory__then_it_prints_the_pin_and_changes_no_memory_byte_or_commit(case, base_project, run_environ):
    outcome = run_case(case, base_project, run_environ)
    assert_unchanged(outcome)
    assert_pinned(outcome, PINS / case.case_id)


@pytest.mark.parametrize("case_id", sorted(PANE_LOG_FORMS))
def test_pane_log__when_the_memory_holds_a_pane_write_and_a_commit_that_only_claims_the_channel__then_it_lists_the_write_and_flags_the_other(
    case_id, base_project, run_environ
):
    window = RunWindow.opened()
    memory = base_project / MEMORY_FOLDER
    since = git_output(ToolRunner(run_environ), memory, "rev-parse", "HEAD").strip()
    assert run_owner(base_project, run_environ, keyed_launch(base_project, run_environ, answer_action(base_project)), window).exit_code == 0
    git_output(ToolRunner(run_environ), memory, "commit", "--quiet", "--allow-empty", "-m", CLAIMS_THE_CHANNEL)
    outcome = run_harness(base_project, run_environ, ("pane-log", "--since", since, *PANE_LOG_FORMS[case_id]), window, watch_project=True)
    assert_unchanged(outcome)
    assert_pinned(outcome, PINS / case_id)
