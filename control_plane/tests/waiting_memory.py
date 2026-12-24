"""A memory for the waiting list, every value invented: a record for each reason the owner's waiting rule gives and for each
way a record falls out of it, records two reasons hold, two modules, every priority group, an undated record, and two ids
whose natural order is not their text order. The last three records wait on no live ticket, so Waiting for you leaves them out."""

from __future__ import annotations

import json
from collections.abc import Mapping

from control_plane.tests.list_memory import task
from control_plane.tests.record_memory import record_text

BILLING = "billing"
SHIPPING = "shipping"
QUESTIONS, DECISIONS, ESCALATIONS = "inbox/helm", "decisions", "escalations"
# What the Waiting screen must show, and the one text it must not: options sit under a heading per kind.
ESCALATED_OPTIONS = "Pay from the billing account, or from the reserve."
ESCALATED_RECOMMENDATION = "Use the reserve this month."
TEAM_OPTIONS = "Send it by post, or by courier."
STRAY_OPTIONS = "A heading the question's writer never writes."
# Every question sits on its module's feature in progress unless its front matter names another, so each waits on a live ticket.
ACTIVE_FEATURES = {BILLING: "BIL-901", SHIPPING: "SHP-901"}
WAITING_ROADMAPS = {
    f"modules/{BILLING}/roadmap.json": json.dumps({"module": BILLING, "features": [
        task("BIL-901", "In progress", "in_progress"), task("BIL-902", "Pending", "pending"), task("BIL-903", "Retired", "retired")]}) + "\n",
    f"modules/{SHIPPING}/roadmap.json": json.dumps({"module": SHIPPING, "features": [task("SHP-901", "In progress", "in_progress")]}) + "\n",
}


def record_file(folder: str, record_id: str, title: str, front: Mapping[str, str],
                sections: Mapping[str, str] | None = None) -> tuple[str, str]:
    """One record file: its front matter, its heading, then a `## ` section per name."""
    body = "".join(f"\n## {name}\n{text}\n" for name, text in (sections or {}).items())
    return f"{folder}/{record_id}.md", record_text({"id": record_id, **front}, f"# {record_id} · {title}\n{body}")


def question_file(record_id: str, title: str, front: Mapping[str, str], sections: Mapping[str, str] | None = None) -> tuple[str, str]:
    """A question on its module's feature in progress, unless its front matter names another feature."""
    return record_file(QUESTIONS, record_id, title, {"feature": ACTIVE_FEATURES[front["module"]], **front}, sections)


WAITING_RECORDS = [
    # An open escalation shows the question it names, which is tagged for the owner too: two reasons hold it.
    record_file(ESCALATIONS, "E-9001", "Which account pays?", {"status": "open", "question": "Q-billing-9001", "module": SHIPPING,
                "recorded_at": "2026-03-03T09:00:00Z"}, {"Options": ESCALATED_OPTIONS, "Recommendation": ESCALATED_RECOMMENDATION}),
    question_file("Q-billing-9001", "Which account pays the invoice?", {"status": "open", "module": BILLING,
                "tags": "[owner-only]", "priority": "P1", "recorded_at": "2026-03-01T09:00:00Z"},
                {"Question": "Which account pays the invoice?", "Options the team sees": "Pay by card, or pay by cheque.",
                 "What the team would do": "Pay by card."}),
    # A closed escalation no longer waits.
    record_file(ESCALATIONS, "E-9002", "Which courier?", {"status": "closed", "decision": "D-T-9002", "recorded_at": "2026-03-02T12:00:00Z"},
                {"Options": "The first, or the second."}),
    # An open escalation whose question is missing waits itself.
    record_file(ESCALATIONS, "E-9003", "Which carrier?", {"status": "open", "question": "Q-billing-9099", "module": SHIPPING,
                "recorded_at": "2026-03-04T09:00:00Z"}, {"Options": "By road, or by rail.", "Recommendation": "By rail."}),
    # A held default that an open escalation also names waits as the escalation's.
    record_file(ESCALATIONS, "E-9004", "Who signs the reminder?", {"status": "open", "question": "Q-billing-9011", "module": BILLING,
                "recorded_at": "2026-03-05T09:00:00Z"}, {"Recommendation": "The desk signs it."}),
    question_file("Q-billing-9011", "Who signs the reminder?", {"status": "open", "module": BILLING,
                "held_until": "owner-ok", "lead_answer": "D-T-9004", "recorded_at": "2026-03-11T09:00:00Z"}),
    record_file(DECISIONS, "D-T-9004", "The desk signs reminders", {"status": "active", "recorded_at": "2026-03-11T10:00:00Z"},
                {"Decision": "The desk signs reminders."}),
    # A default held until the owner says ok waits on its decision.
    question_file("Q-billing-9002", "How are invoices numbered?", {"status": "open", "module": BILLING,
                "held_until": "owner-ok", "lead_answer": "D-T-9001", "priority": "P0", "recorded_at": "2026-03-02T09:00:00Z"}),
    record_file(DECISIONS, "D-T-9001", "Invoices are numbered per year", {"status": "pending-review",
                "recorded_at": "2026-03-02T10:00:00Z"}, {"Decision": "Number the invoices per year."}),
    # A default held for a decision that is missing falls through to a later reason: its taste tag.
    question_file("Q-billing-9003", "Which font do invoices use?", {"status": "open", "module": BILLING,
                "held_until": "owner-ok", "lead_answer": "D-T-9099", "tags": "[taste]", "recorded_at": "2026-03-03T10:00:00Z"}),
    # A lead's answer that is not held waits with the decision it gave.
    question_file("Q-shipping-9003", "Which day do parcels ship?", {"status": "open", "module": SHIPPING,
                "lead_answer": "D-T-9002", "priority": "P2", "recorded_at": "2026-03-04T10:00:00Z"}),
    record_file(DECISIONS, "D-T-9002", "Parcels ship on Mondays", {"status": "active", "recorded_at": "2026-03-04T11:00:00Z"},
                {"Decision": "Ship on Mondays."}),
    # Questions for the owner: by each tag, by kind, a partial one, one with no time written.
    question_file("Q-billing-9005", "How is the invoice sent?", {"status": "open", "module": BILLING, "tags": "[owner]",
                "priority": "P1", "recorded_at": "2026-03-05T10:00:00Z"},
                {"Question": "How is the invoice sent?", "Options the team sees": TEAM_OPTIONS, "Options": STRAY_OPTIONS,
                 "What the team would do": "Send it by courier."}),
    question_file("Q-shipping-9001", "Which courier ships abroad?", {"status": "open", "module": SHIPPING,
                "tags": "[owner-only]", "priority": "P3", "recorded_at": "2026-03-06T10:00:00Z"}),
    question_file("Q-billing-9006", "May the desk refund?", {"status": "open", "module": BILLING,
                "kind": "authorization", "recorded_at": "2026-03-07T10:00:00Z"}),
    question_file("Q-billing-9008", "Is a late fee charged?", {"status": "partial", "module": BILLING, "tags": "[owner]",
                "priority": "P7", "recorded_at": "2026-03-09T10:00:00Z"}),
    question_file("Q-shipping-9002", "Who packs the parcels?", {"status": "open", "module": SHIPPING, "tags": "[owner]",
                "priority": "P3"}),
    # The same priority and day: natural order puts 909 before 9010, text order would not.
    question_file("Q-billing-909", "Who reads the meter?", {"status": "open", "module": BILLING, "tags": "[owner]",
                "priority": "P3", "recorded_at": "2026-03-10T09:00:00Z"}),
    question_file("Q-billing-9010", "Who orders the paper?", {"status": "open", "module": BILLING, "tags": "[owner]",
                "priority": "P3", "recorded_at": "2026-03-10T08:00:00Z"}),
    # Helm's own questions, one also tagged for the owner.
    question_file("Q-helm-9001", "Which memory is current?", {"status": "open", "module": BILLING,
                "recorded_at": "2026-03-08T10:00:00Z"}),
    question_file("Q-helm-9002", "May Helm close the module?", {"status": "open", "module": BILLING, "tags": "[owner]",
                "recorded_at": "2026-03-08T11:00:00Z"}),
    # Out of the list: an answered owner question, and a plain open one.
    question_file("Q-billing-9007", "Was the old fee kept?", {"status": "answered", "module": BILLING,
                "tags": "[owner-only]", "recorded_at": "2026-03-01T08:00:00Z"}),
    question_file("Q-billing-9012", "Which printer is used?", {"status": "open", "module": BILLING,
                "recorded_at": "2026-03-12T08:00:00Z"}),
    # A decision waiting for review.
    record_file(DECISIONS, "D-T-9003", "Invoices carry a due date", {"status": "pending-review", "module": BILLING, "question": "Q-billing-9012",
                "recorded_at": "2026-03-12T09:00:00Z"}, {"Decision": "Print a due date on every invoice."}),
    # On no live ticket, so Waiting for you leaves them out: owner questions on a pending and on a retired feature, and a decision
    # that names no question.
    question_file("Q-billing-9013", "May the desk waive a fee?", {"status": "open", "module": BILLING, "tags": "[owner]",
                  "feature": "BIL-902", "recorded_at": "2026-03-13T09:00:00Z"}),
    question_file("Q-billing-9014", "Which tax rate applies?", {"status": "open", "module": BILLING, "tags": "[owner]",
                  "feature": "BIL-903", "recorded_at": "2026-03-13T10:00:00Z"}),
    record_file(DECISIONS, "D-T-9005", "Invoices are archived yearly", {"status": "pending-review", "module": BILLING,
                "recorded_at": "2026-03-13T11:00:00Z"}, {"Decision": "Archive the invoices once a year."}),
]
WAITING_MEMORY_FILES = {"STANDARD.md": "# STANDARD\n", **WAITING_ROADMAPS, **dict(WAITING_RECORDS)}
