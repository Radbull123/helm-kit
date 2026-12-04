"""Every harness command that writes a record, run once on the base memory with its whole outcome pinned: the exit
code, both streams, the bytes of each memory file it wrote and each commit it made (author, subject, body, trailers)."""

from __future__ import annotations

import pytest

from kit.tests.harness_runs import OUTCOMES, OWNER, HarnessCase, assert_pinned, run_case

PINS = OUTCOMES / "writes"
SOURCE = "chat 2026-01-16"
WRITE_CASES = (
    HarnessCase(case_id="decide", words=(
        "decide", "billing", "--statement", "Invoices carry the shop's postal address.", "--decided-by", OWNER,
        "--category", "domain", "--title", "Invoices carry the address", "--why", "The owner asked for it.",
        "--source", SOURCE, "--provenance", "user-confirmed",
    )),
    HarnessCase(case_id="recategorise", words=("recategorise", "D-CTO-0001", "--category", "data", "--why", "It is about stored numbers.")),
    HarnessCase(case_id="ask-new", words=(
        "ask", "ops", "--question", "Where do the backups live?", "--priority", "P2", "--category", "architecture",
        "--would-do", "Keep them in the servers' region.", "--why", "The move needs a backup plan.", "--source", SOURCE,
    )),
    HarnessCase(case_id="ask-revision", words=(
        "ask", "billing", "Q-billing-0001", "--question", "Which year starts the invoice count, calendar or fiscal?",
        "--reword", "--why", "The owner asked to name both.", "--source", SOURCE,
    )),
    HarnessCase(case_id="answer", words=(
        "answer", "Q-billing-0002", "--answer", "Yes, before payment.", "--answered-by", OWNER, "--decision", "D-T-0001",
        "--why", "The owner answered in chat.", "--source", SOURCE, "--provenance", "user-confirmed",
    )),
    HarnessCase(case_id="claim", words=("claim", "Q-billing-0001", "--why", "The lead takes it.")),
    HarnessCase(case_id="claim-release", words=("claim", "Q-billing-0002", "--release", "--why", "The lead hands it back.")),
    HarnessCase(case_id="qa", words=("qa", "billing", "Q-billing-0003", "--why", "The team read the answer.")),
    HarnessCase(case_id="escalate", words=(
        "escalate", "billing", "--question", "Q-billing-0002", "--reason", "criterion:precedent_active",
        "--title", "Sending before payment", "--recommendation", "Send the invoice before payment.",
        "--why", "No active precedent covers it.", "--source", SOURCE,
    )),
    HarnessCase(case_id="act-request", words=(
        "act", "billing", "--kind", "email", "--target", "the shop's bank", "--status", "requested",
        "--why", "The bank confirms the account.", "--source", SOURCE, "--provenance", "user-confirmed",
    )),
    HarnessCase(case_id="act-outcome", words=(
        "act", "billing", "--id", "A-billing-0001", "--status", "succeeded", "--receipt", "reply of 2026-01-16",
        "--why", "The accountant replied.", "--source", SOURCE,
    )),
    HarnessCase(case_id="evidence", words=(
        "evidence", "billing", "--criterion", "AC-BIL-1", "--checker", OWNER, "--artifact-rev", "9b8c7d6",
        "--result", "pass", "--feature", "BIL-003", "--why", "Checked again on the new build.", "--source", SOURCE,
        "--provenance", "user-confirmed",
    )),
    HarnessCase(case_id="feature-change", words=("feature", "billing", "BIL-001", "--status", "in_progress", "--why", "Work on BIL-001 starts.")),
    HarnessCase(case_id="feature-add", words=(
        "feature", "billing", "next", "--add", "--iteration", "I1", "--title", "Send a payment reminder", "--why", "Late payers need one.",
    )),
    HarnessCase(case_id="feature-decided-change", words=(
        "feature", "billing", "BIL-001", "--title", "Send PDF invoices", "--decision", "D-T-0001", "--why", "The decision names the change.",
    )),
    HarnessCase(case_id="iteration", words=(
        "iteration", "billing", "I1", "--add-acceptance", "AC-BIL-2: A refund gets its own number.", "--why", "Refunds are in scope.",
    )),
    HarnessCase(case_id="learn", words=(
        "learn", "billing", "--topic", "invoices.md", "--claim", "A refund number shares the invoice sequence.",
        "--source", SOURCE, "--why", "The owner said so.",
    )),
    HarnessCase(case_id="digest-build", words=("digest", "build", "--date", "2026-01-15", "--why", "Rebuilt after the escalation.")),
    HarnessCase(case_id="verdict-ok", words=("verdict", "D-CTO-0001", "ok", "--source", SOURCE)),
    HarnessCase(case_id="verdict-no", words=("verdict", "D-CTO-0001", "no:", "refunds", "share", "the", "invoice", "sequence", "--source", SOURCE)),
    HarnessCase(case_id="verdict-clarify", words=("verdict", "D-CTO-0001", "clarify:", "only", "full", "refunds", "get", "a", "number", "--source", SOURCE)),
)


@pytest.mark.parametrize("case", WRITE_CASES, ids=lambda case: case.case_id)
def test_write_command__when_given_a_valid_request_on_the_base_memory__then_its_whole_outcome_matches_the_pin(case, base_project, run_environ):
    assert_pinned(run_case(case, base_project, run_environ), PINS / case.case_id)
