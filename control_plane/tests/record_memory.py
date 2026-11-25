"""One record of each kind, invented, holding every case the record tests read: provenance, a preamble, "none" sections,
texts past main's old cuts, and a record named only in another's source."""

from __future__ import annotations

import json
from collections.abc import Mapping

MODULE = "billing"
LONG_TITLE = "invoice " * 49 + "invoices"  # 400 characters
LONG_GOAL = "goal " * 100  # 500 characters
LONG_TEXT = "word " * 1399 + "words"  # 7,000 characters
# Author and committer time of the fixture's one commit, so the task's created_at is known.
FIXED_DATE_ENVIRON = {"GIT_AUTHOR_DATE": "2026-02-01T08:00:00Z", "GIT_COMMITTER_DATE": "2026-02-01T08:00:00Z"}
TASK_CREATED_AT = "2026-02-01T08:00:00Z"


def record_text(front: Mapping[str, str], body: str) -> str:
    """A memory record file: `key: value` front matter between fences, then the body."""
    return "---\n" + "".join(f"{key}: {value}\n" for key, value in front.items()) + "---\n" + body


ROADMAP = {"module": MODULE, "iterations": [{"id": "I1", "goal": LONG_GOAL}],
           "features": [{"id": "BIL-901", "title": LONG_TITLE, "status": "in_progress", "iteration": "I1", "priority": 2,
                         "depends_on": [], "decision_refs": ["D-T-9001"], "passes_review": False,
                         "acceptance": ["Every invoice carries a yearly number"], "legacy_ids": []}]}
RECORD_MEMORY_FILES = {
    "STANDARD.md": "# STANDARD\n",
    f"modules/{MODULE}/roadmap.json": json.dumps(ROADMAP) + "\n",
    "inbox/helm/archive/Q-billing-9001.md": record_text(
        {"id": "Q-billing-9001", "status": "answered", "module": MODULE, "priority": "P1", "blocking": "true",
         "feature": "BIL-901", "tags": "[numbering, invoices]", "recorded_at": "2026-03-01T09:00:00Z",
         "recorded_by": "claude-code", "source": "chat 2026-03-01"},
        "# Q-billing-9001 · How are invoices numbered?\n\n## Question\nPer year or per customer?\n"),
    "outbox/billing/Q-billing-9001.answered.md": record_text(
        {"question": "Q-billing-9001", "decision": "D-T-9001", "answered_by": "human:owner", "answered_at": "2026-03-02T10:00:00Z"},
        LONG_TEXT + "\n"),
    "decisions/D-T-9001.md": record_text(
        {"id": "D-T-9001", "recorded_by": "claude-code", "source": "chat 2026-03-02", "question": "Q-billing-9001",
         "modules": "[billing]", "category": "domain", "desk": "owner", "decided_by": "human:owner", "status": "active",
         "precedents": "[]", "tags": "[numbering]", "recorded_at": "2026-03-02T10:15:00Z"},
        "# D-T-9001 · Invoices are numbered per year\n\nRecorded from the billing review.\n\n## Decision\n"
        "Number invoices per calendar year, as #12 does.\n\n## Why\nQ-billing-9001 asked it.\n\n## Alternatives\nnone\n\n"
        "## Notes\n" + LONG_TEXT + "\n"),
    "decisions/D-T-9002.md": record_text(
        {"id": "D-T-9002", "status": "pending-review", "category": "process", "decided_by": "lead",
         "recorded_at": "2026-03-05T09:00:00Z", "recorded_by": "claude-code", "source": "chat 2026-03-05"},
        "# D-T-9002 · Invoices are sent by mail\n\n## Decision\nSend them by mail.\n"),
    "escalations/E-9001.md": record_text(
        {"id": "E-9001", "status": "open", "question": "Q-billing-9001", "module": MODULE,
         "recorded_at": "2026-03-01T12:00:00Z", "recorded_by": "claude-code", "source": "chat 2026-03-01"},
        "# E-9001 · Which year starts the count?\n\n## Options\nnone\n"),
    f"modules/{MODULE}/evidence/EV-billing-9001.md": record_text(
        {"id": "EV-billing-9001", "feature": "BIL-901", "criterion": "Every invoice carries a yearly number",
         "result": "pass", "recorded_at": "2026-03-03T08:00:00Z", "recorded_by": "claude-code",
         "source": "noted while reading A-billing-9001"}, ""),
    f"modules/{MODULE}/actions/A-billing-9001.md": record_text(
        {"id": "A-billing-9001", "kind": "deploy", "target": "staging", "status": "succeeded",
         "recorded_at": "2026-03-04T08:00:00Z", "recorded_by": "claude-code", "source": "deploy log"}, ""),
}
