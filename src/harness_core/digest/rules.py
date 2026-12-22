"""What a digest day holds, worked out from records already read: nothing here runs git or opens a file."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from harness_core.digest.models import Status
from harness_core.harness import Digest, DigestDecisionRow, RecordFile


def newest_open_days(digests: list[Digest]) -> dict[str, date]:
    """For each decision a digest lists with an empty Verdict cell, the newest such day. `digests` come oldest first."""
    return {row.decision_id: digest.day for digest in digests for row in digest.decisions if not row.verdict}


def waits_on(digest: Digest, open_days: dict[str, date], decision_of: Callable[[str], RecordFile | None]) -> list[DigestDecisionRow]:
    """The rows of one day that wait for a verdict: an empty cell, no newer digest listing it open again, and still pending
    review. `decision_of` is asked only about such a row, so the list of days reads no other decision."""
    def is_pending(decision_id: str) -> bool:
        decision = decision_of(decision_id)
        return decision is not None and decision.fields.get("status") == Status.PENDING_REVIEW

    return [row for row in digest.decisions if not row.verdict and open_days[row.decision_id] == digest.day and is_pending(row.decision_id)]
