"""Every harness command that only reads, run on the base memory: what it prints is pinned whole, and it changes no
memory byte and makes no commit."""

from __future__ import annotations

import pytest

from kit.tests.harness_runs import OUTCOMES, OWNER, HarnessCase, assert_pinned, assert_unchanged, run_case

PINS = OUTCOMES / "reads"
SWEEP_DAYS = 2
READ_CASES = (
    HarnessCase(case_id="status-billing", words=("status", "billing")),
    HarnessCase(case_id="status-helm", words=("status", "helm")),
    HarnessCase(case_id="handoff", words=("handoff", "billing")),
    HarnessCase(case_id="labels", words=("labels",)),
    HarnessCase(case_id="brief", words=("brief", "billing")),
    HarnessCase(case_id="brief-topic", words=("brief", "billing", "--topic", "refunds")),
    HarnessCase(case_id="complete-feature-done", words=("complete", "billing", "BIL-003")),
    HarnessCase(case_id="complete-feature-open", words=("complete", "billing", "BIL-001")),
    HarnessCase(case_id="complete-iteration", words=("complete", "billing", "I1")),
    HarnessCase(case_id="related-questions-record", words=("related-questions", "K-001")),
    # The sweep reads records by their own time, so its one record is written inside the case's window.
    HarnessCase(
        case_id="related-questions-days",
        words=("related-questions", "--days", str(SWEEP_DAYS)),
        sweep_days=SWEEP_DAYS,
        setup=((
            "decide", "billing", "--statement", "The invoice count starts in the calendar year.", "--decided-by", OWNER,
            "--category", "domain", "--why", "The owner chose the calendar year.", "--source", "chat 2026-01-16",
        ),),
    ),
    HarnessCase(case_id="search", words=("search", "invoice", "number")),
    HarnessCase(case_id="search-active-module", words=("search", "invoice", "--active", "--module", "billing")),
    HarnessCase(case_id="rectag-question", words=("rectag", "Q-billing-0001")),
    HarnessCase(case_id="rectag-decision", words=("rectag", "D-T-0001")),
    HarnessCase(case_id="rectag-empty", words=("rectag", "Q-ops-0001")),
)


@pytest.mark.parametrize("case", READ_CASES, ids=lambda case: case.case_id)
def test_read_command__when_run_on_the_base_memory__then_it_prints_the_pin_and_changes_no_memory_byte_or_commit(case, base_project, run_environ):
    outcome = run_case(case, base_project, run_environ)
    assert_unchanged(outcome)
    assert_pinned(outcome, PINS / case.case_id)
