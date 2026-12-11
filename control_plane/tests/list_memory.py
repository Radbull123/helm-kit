"""A memory for the list screens and their collections, every value invented: tasks in each board status and one in none,
tasks, questions and decisions carrying a retired mark (a decision only part of it), a task in an iteration named retired
that carries none, iterations written as text, as a number and not at all, ids whose natural order is not their text order,
questions in every state and priority group in two modules, and a decision of every status and author group."""

from __future__ import annotations

import json
from collections.abc import Iterable

from control_plane.tests.record_memory import RETIRED_MARK, record_text

BILLING = "billing"
SHIPPING = "shipping"
BILLING_ROADMAP = f"modules/{BILLING}/roadmap.json"
# Git dates a task by the commit that first added it: most on the first day, one on a later day, one never committed.
FIRST_DAY_ENVIRON = {"GIT_AUTHOR_DATE": "2026-02-01T08:00:00Z", "GIT_COMMITTER_DATE": "2026-02-01T08:00:00Z"}
LATER_DAY_ENVIRON = {"GIT_AUTHOR_DATE": "2026-02-05T08:00:00Z", "GIT_COMMITTER_DATE": "2026-02-05T08:00:00Z"}
LATER_DAY_TASK = "BIL-904"
UNCOMMITTED_TASK = "BIL-9010"  # after BIL-908 by number, before BIL-902 as text


def task(task_id: str, title: str, status: str, iteration: object = None, priority: object = None,
         decisions: Iterable[str] = (), labels: list[str | None] | None = None, severity: str | None = None, **extra: object) -> dict[str, object]:
    feature: dict[str, object] = {"id": task_id, "title": title, "status": status, "decision_refs": list(decisions)}
    if iteration is not None:
        feature["iteration"] = iteration
    if priority is not None:
        feature["priority"] = priority
    if labels is not None:
        feature["labels"] = labels
    if severity is not None:
        feature["severity"] = severity
    feature.update(extra)
    return feature


BILLING_TASKS = [
    task("BIL-901", "Number the invoices", "pending", "I1", 2, labels=["oauth2", "invoices"], severity="major",
         acceptance=["AC-billing-1: Every invoice carries a number", "AC-billing-2: Every invoice names its payer"],
         retired_acceptance={"AC-billing-2": RETIRED_MARK}),
    task("BIL-902", "Send the invoices", "in_progress", "I1", "P1", labels=["mailing", None]),
    task("BIL-903", "Archive the invoices", "blocked", "I2", 10, decisions=["D-L-9001"]),
    task("BIL-904", "Close the year", "done", "I2"),
    task("BIL-905", "Drop the fax", "cancelled", "I1"),
    # An iteration named retired and no mark: live.
    task("BIL-906", "Print on paper", "done", "retired"),
    task("BIL-907", "Name the payer", "blocked", 3, "P2"),
    task("BIL-908", "Name the payee", "blocked", **dict.fromkeys(RETIRED_MARK)),
    task("BIL-9010", "Name the bank", "pending", "I1"),
    task("BIL-911", "Fax the summary", "done", "I2", **RETIRED_MARK),
]


def billing_roadmap(left_out: frozenset[str] = frozenset()) -> str:
    """The billing roadmap, with the tasks named in `left_out` not yet added."""
    features = [feature for feature in BILLING_TASKS if feature["id"] not in left_out]
    return json.dumps({"module": BILLING, "features": features}) + "\n"


def question(question_id: str, title: str, status: str, module: str, recorded_at: str = "", **front: str) -> tuple[str, str]:
    fields = {"id": question_id, "status": status, "module": module, **front}
    if recorded_at:
        fields["recorded_at"] = recorded_at
    return f"inbox/helm/{question_id}.md", record_text(fields, f"# {question_id} · {title}\n\n## Question\n{title}\n")


def decision(decision_id: str, title: str, status: str, recorded_at: str = "", **front: str) -> tuple[str, str]:
    fields = {"id": decision_id, "status": status, **front}
    if recorded_at:
        fields["recorded_at"] = recorded_at
    return f"decisions/{decision_id}.md", record_text(fields, f"# {decision_id} · {title}\n\n## Decision\n{title}.\n")


QUESTIONS = [
    question("Q-billing-9001", "Which bank sends the invoices?", "open", BILLING, "2026-03-01T09:00:00Z",
             priority="P0", blocking="true", feature="BIL-903"),
    question("Q-billing-9002", "Who signs the invoices?", "partial", BILLING, "2026-03-02T09:00:00Z",
             priority="P1", blocking="false", feature="BIL-902", tags="[OAuth2, invoices]"),
    question("Q-billing-9003", "Is the number kept per year?", "answered", BILLING, "2026-03-03T09:00:00Z",
             priority="P2", feature="BIL-901"),
    question("Q-billing-9004", "Does .* match every archive?", "open", BILLING, "2026-03-04T09:00:00Z", priority="P7", tags="[Straße]"),
    question("Q-billing-9005", "Where is the payee named?", "open", BILLING, blocking="true"),
    question("Q-shipping-9001", "Which courier ships the invoices?", "open", SHIPPING, "2026-03-01T10:00:00Z", priority="P3",
             tags="oauth2, couriers"),
    question("Q-shipping-9002", "When does shipping start?", "partial", SHIPPING, "2026-03-02T10:00:00Z",
             priority="P1", blocking="true"),
    question("Q-billing-9006", "Who prints the summary?", "open", BILLING, "2026-03-06T09:00:00Z", priority="P0", feature="BIL-901",
             **RETIRED_MARK),
]
DECISIONS = [
    decision("D-L-9001", "Invoices go out on Mondays", "pending-review", "2026-03-05T09:00:00Z", decided_by="lead:billing"),
    decision("D-L-9002", "Invoices are numbered per customer", "superseded", "2026-03-01T09:00:00Z",
             decided_by="default:numbering"),
    decision("D-L-9003", "Invoices are sent by fax", "revoked", "2026-03-03T09:00:00Z", decided_by="inferred:review"),
    decision("D-L-9004", "Invoices are kept for ten years", "proposed"),
    decision("D-L-9005", "Invoices are faxed weekly", "active", retired_reason="duplicate"),
    decision("D-P-9001", "Invoices name the payee", "active", "2026-03-04T09:00:00Z", decided_by="human:product", tags="[oauth2]"),
    decision("D-T-9001", "Invoices are numbered per year", "active", "2026-03-06T10:00:00Z", decided_by="human:owner",
             question="Q-billing-9003"),
]
LIST_MEMORY_FILES = {
    "STANDARD.md": "# STANDARD\n",
    BILLING_ROADMAP: billing_roadmap(),
    f"modules/{SHIPPING}/roadmap.json": json.dumps({"module": SHIPPING, "features": [
        task("SHP-901", "Ship the invoices", "pending", "I1")]}) + "\n",
    **dict(QUESTIONS),
    **dict(DECISIONS),
    "escalations/E-9001.md": record_text({"id": "E-9001", "status": "open", "recorded_at": "2026-03-01T12:00:00Z"},
                                         "# E-9001 · Which year starts the count?\n\n## Options\nA or B.\n"),
    f"modules/{BILLING}/evidence/EV-billing-9001.md": record_text(
        {"id": "EV-billing-9001", "feature": "BIL-901", "criterion": "Every invoice carries a number", "result": "pass",
         "recorded_at": "2026-03-03T08:00:00Z"}, ""),
    f"modules/{BILLING}/actions/A-billing-9001.md": record_text(
        {"id": "A-billing-9001", "kind": "deploy", "target": "staging", "status": "succeeded",
         "recorded_at": "2026-03-04T08:00:00Z"}, ""),
}
