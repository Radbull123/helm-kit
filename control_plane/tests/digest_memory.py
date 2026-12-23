"""Two digest days for the digest page, every value invented: the newer lists one decision that still waits and carries a planted
email, the older one lists a decision that was approved after its digest was built."""

from __future__ import annotations

from control_plane.tests.record_memory import record_text
from kit.tests.roadmap_runs import MODULE, feature, roadmap, roadmap_text

OLDER_DAY, NEWER_DAY = "2026-11-05", "2026-11-06"
SETTLED_ID, WAITING_ID = "D-T-9101", "D-T-9102"
PLANTED_EMAIL = "billing@example.com"
# The one commit is older than both days, so harness has a memory to compare each window with.
DIGEST_DATE_ENVIRON = {"GIT_AUTHOR_DATE": "2026-11-01T08:00:00Z", "GIT_COMMITTER_DATE": "2026-11-01T08:00:00Z"}


def digest_text(day: str, decision_id: str, summary: str = "Invoices now go out by email.",
                owner_row: str = "| none |  |  |  |  |") -> str:
    """A digest file as harness digest build writes it, Summary included, written out by hand."""
    return "\n".join([
        f"# Digest · {day}", "", "## Summary", summary, "",
        "## Decisions pending review", "| Decision | Module | Question | Helm answer | Precedent | Verdict |", "|---|---|---|---|---|---|",
        f"| {decision_id} | {MODULE} | none | Number the invoices per year. | none |  |", "",
        "## Open escalations", "| Escalation | Module | Question | Reason | Waiting teams |", "|---|---|---|---|---|", "| none |  |  |  |  |", "",
        "## Owner records", "| Owner record | Kind | Channel | Words | Commit |", "|---|---|---|---|---|", owner_row, "",
        "## Open warnings", "| Warning | Module | Feature | Level |", "|---|---|---|---|", "| none |  |  |  |", "",
        "## Confirmed unchanged", "none", ""])


def decision_text(decision_id: str, status: str) -> str:
    front = {"id": decision_id, "status": status, "modules": f"[{MODULE}]", "category": "process", "decided_by": "lead",
             "recorded_at": f"{OLDER_DAY}T09:00:00Z", "recorded_by": "claude-code", "source": f"chat {OLDER_DAY}"}
    return record_text(front, f"# {decision_id} · Number invoices per year\n\n## Decision\nNumber the invoices per year.\n")


DIGEST_MEMORY_FILES = {
    "STANDARD.md": "# STANDARD\n",
    f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([feature("BIL-901")])),
    f"decisions/{SETTLED_ID}.md": decision_text(SETTLED_ID, "active"),
    f"decisions/{WAITING_ID}.md": decision_text(WAITING_ID, "pending-review"),
    f"digest/{OLDER_DAY}.md": digest_text(OLDER_DAY, SETTLED_ID),
    # The commit hash has letters, so the scrub does not take it for a long number.
    f"digest/{NEWER_DAY}.md": digest_text(NEWER_DAY, WAITING_ID, f"Send the invoices to {PLANTED_EMAIL}.",
                                          f"| D-T-9103 | decision | helm-chat | Send it to {PLANTED_EMAIL}. | a1b2c3d4e |"),
}
