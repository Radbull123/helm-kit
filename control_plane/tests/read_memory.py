"""A memory with one record of each kind the read screens draw, committed at a fixed moment so its views are the same on every run."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from harness_control_plane.layout import ProjectLocations
from kit.tests.helm_kit_runs import make_repo

# git dates every roadmap task by its first commit, so the one commit is dated by hand.
COMMIT_MOMENT = "2026-11-02T09:00:00+00:00"
READ_MEMORY_FOLDER = "helm-memory"
BILLING_ROADMAP = {
    "module": "billing",
    "iterations": [{"id": "it-1", "goal": "Invoices go out"}, {"id": "retired", "goal": "Dropped work"}],
    "features": [
        {"id": "BIL-001", "title": "Send the invoice", "status": "in_progress", "iteration": "it-1", "priority": "P1",
         "decision_refs": ["D-T-0001"], "acceptance": ["the invoice reaches the customer"]},
        {"id": "BIL-002", "title": "Retry a failed payment", "status": "pending", "iteration": "it-1", "priority": "P2"},
        {"id": "BIL-003", "title": "Refund by card", "status": "blocked", "iteration": "it-2", "priority": 0},
        {"id": "BIL-004", "title": "Export to the ledger", "status": "done", "iteration": "it-2"},
        {"id": "BIL-005", "title": "Fax the invoice", "status": "pending", "iteration": "retired", "priority": "P3"},
    ],
}
SHIPPING_ROADMAP = {"module": "shipping", "features": [{"id": "SHP-001", "title": "Print the label", "status": "done", "iteration": "it-1"}]}
OPEN_DIGEST = """# Digest 2026-11-05

## Decisions pending review
| Id | Title | By | Question | Recorded | Verdict |
|---|---|---|---|---|---|
| D-CTO-0007 | Archive paid invoices after a year | default:policy | none | 2026-11-05 |  |
"""


def record_text(front: Mapping[str, str], heading: str, sections: Mapping[str, str]) -> str:
    """One memory record as the CLI writes it: front matter, a `# id · title` heading, then `## ` sections."""
    lines = ["---", *(f"{key}: {value}" for key, value in front.items()), "---", f"# {heading}", ""]
    for name, text in sections.items():
        lines += [f"## {name}", text, ""]
    return "\n".join(lines)


def note_text(front: Mapping[str, str], body: str = "") -> str:
    return "\n".join(["---", *(f"{key}: {value}" for key, value in front.items()), "---", body, ""])


READ_MEMORY_FILES: dict[str, str] = {
    "STANDARD.md": "# STANDARD\n",
    "modules/billing/roadmap.json": json.dumps(BILLING_ROADMAP) + "\n",
    "modules/shipping/roadmap.json": json.dumps(SHIPPING_ROADMAP) + "\n",
    "inbox/helm/Q-billing-0001.md": record_text(
        {"id": "Q-billing-0001", "from": "billing", "module": "billing", "status": "open", "priority": "P1", "blocking": "true", "feature": "BIL-001", "tags": "[owner]",
         "to": "owner", "recorded_at": "2026-11-03T10:00:00Z"},
        "Q-billing-0001 · Which currency does the invoice use?",
        {"Question": "Euro, or the customer's own currency?", "Options": "Euro only; both.",
         "What the team would do": "Euro only, as D-T-0001 says; see #12."}),
    "inbox/helm/Q-billing-0002.md": record_text(
        {"id": "Q-billing-0002", "from": "billing", "module": "billing", "status": "partial", "priority": "P2", "feature": "BIL-002", "lead_answer": "D-CTO-0003",
         "held_until": "owner-ok", "recorded_at": "2026-11-04T10:00:00Z"},
        "Q-billing-0002 · How often do we retry a payment?", {"Question": "Three times or five?"}),
    "inbox/helm/Q-helm-0003.md": record_text(
        {"id": "Q-helm-0003", "from": "helm", "module": "helm", "status": "open", "recorded_at": "2026-11-04T11:00:00Z"},
        "Q-helm-0003 · Which digest day suits the owner?", {"Question": "Monday or Friday?"}),
    "inbox/helm/Q-billing-0005.md": record_text(
        {"id": "Q-billing-0005", "from": "billing", "module": "billing", "status": "open", "priority": "P0", "feature": "BIL-003", "lead_answer": "D-P-0002",
         "recorded_at": "2026-11-05T09:00:00Z"},
        "Q-billing-0005 · May a refund skip review?",
        {"Question": "Under ten euros?", "What the team would do": "Skip review under ten euros."}),
    "inbox/helm/Q-billing-0006.md": record_text(
        {"id": "Q-billing-0006", "from": "billing", "module": "billing", "status": "open", "priority": "P2", "kind": "authorization", "recorded_at": "2026-11-06T09:00:00Z"},
        "Q-billing-0006 · May the team send invoices by email?", {"Question": "May we?"}),
    "inbox/helm/archive/Q-shipping-0004.md": record_text(
        {"id": "Q-shipping-0004", "from": "shipping", "module": "shipping", "status": "answered", "feature": "SHP-001", "recorded_at": "2026-10-30T09:00:00Z"},
        "Q-shipping-0004 · Which label printer do we use?", {"Question": "The old one or the new one?"}),
    "decisions/D-T-0001.md": record_text(
        {"id": "D-T-0001", "status": "active", "decided_by": "human:owner", "category": "product", "recorded_at": "2026-11-01T09:00:00Z"},
        "D-T-0001 · Invoices go out in euro", {"Decision": "Every invoice is in euro."}),
    "decisions/D-P-0002.md": record_text(
        {"id": "D-P-0002", "status": "superseded", "decided_by": "human:mira", "question": "Q-shipping-0004",
         "superseded_by": "D-T-0001", "recorded_at": "2026-10-30T12:00:00Z"},
        "D-P-0002 · Keep the old label printer", {"Decision": "Use the old printer."}),
    "decisions/D-CTO-0003.md": record_text(
        {"id": "D-CTO-0003", "status": "pending-review", "decided_by": "lead", "question": "Q-billing-0002",
         "recorded_at": "2026-11-04T12:00:00Z"},
        "D-CTO-0003 · Retry a payment three times", {"Decision": "Retry three times, a day apart."}),
    "decisions/D-CTO-0007.md": record_text(
        {"id": "D-CTO-0007", "status": "pending-review", "decided_by": "default:policy", "recorded_at": "2026-11-05T12:00:00Z"},
        "D-CTO-0007 · Archive paid invoices after a year", {"Decision": "Archive after a year."}),
    # an email in the Recommendation: the waiting item must show it scrubbed, yet take its rec tag from the raw text
    "escalations/E-0001.md": record_text(
        {"id": "E-0001", "status": "open", "question": "Q-billing-0001", "recorded_at": "2026-11-03T12:00:00Z"},
        "E-0001 · The currency blocks the invoice", {"Options": "Euro only; both.", "Recommendation": "Euro only; ask billing.lead@example.com first."}),
    "modules/billing/evidence/EV-billing-0001.md": record_text(
        {"id": "EV-billing-0001", "feature": "BIL-002", "criterion": "a failed payment is retried", "result": "pass",
         "recorded_at": "2026-11-02T15:00:00Z"},
        "EV-billing-0001", {"Text": "Retried in #14."}),
    "modules/billing/actions/A-billing-0001.md": record_text(
        {"id": "A-billing-0001", "kind": "deploy", "target": "staging", "status": "done", "recorded_at": "2026-11-02T16:00:00Z"},
        "A-billing-0001", {"Text": "Deployed BIL-001 to staging."}),
    # an email and a token in the answer note, so the record view shows whether memory text is scrubbed
    "outbox/helm/Q-shipping-0004.answered.md": note_text(
        {"question": "Q-shipping-0004", "decision": "D-P-0002", "answered_by": "human:owner", "answered_at": "2026-10-31T09:00:00Z"},
        "Keep the old printer for now; ask ops@example.com, key sk-live-abcdefghijkl0123."),
    "outbox/helm/D-P-0002.corrected.md": note_text({"replaces": "D-P-0002", "decision": "D-T-0001"}),
    "digest/2026-11-05.md": OPEN_DIGEST,
}


# An open question that no digest lists: Waiting for you does not show it, yet the owner can still answer it.
OPEN_QUESTION_OUTSIDE_WAITING: dict[str, str] = {"inbox/helm/Q-shipping-0008.md": record_text(
    {"id": "Q-shipping-0008", "status": "open", "module": "shipping", "recorded_at": "2026-11-06T09:00:00Z"},
    "Q-shipping-0008 · Which printer prints the returns label?", {"Question": "Old or new?", "What the team would do": "Use the new printer."})}


def memory_locations(root: Path, git_environ: Mapping[str, str], files: Mapping[str, str]) -> ProjectLocations:
    """A project under `root` whose memory is one commit holding `files`."""
    workspace = root / "project"
    memory = make_repo(workspace / READ_MEMORY_FOLDER, git_environ, files)
    return ProjectLocations(workspace_root=workspace, memory_dir=memory, state_dir=workspace / ".harness" / "state")


def read_memory_locations(root: Path, git_environ: Mapping[str, str]) -> ProjectLocations:
    return memory_locations(root, {**git_environ, "GIT_AUTHOR_DATE": COMMIT_MOMENT, "GIT_COMMITTER_DATE": COMMIT_MOMENT}, READ_MEMORY_FILES)
