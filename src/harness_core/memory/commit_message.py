"""The text of a commit in the memory, and the trailer keys its log is read back by. It runs no git, so a model can word its own
commit with it."""

from __future__ import annotations

import os

from harness_core.text import one_line

SUBJECT_MAX_LENGTH = 72
SUBJECT_ELLIPSIS = "…"
PANE_CHANNEL = "control-pane"
CHANNEL_TRAILER_KEY = "Channel"
REC_TAG_TRAILER_KEY = "Rec-Tag"
RECORD_TRAILER_KEY = "Record"
STATUS_TRAILER_KEY = "Status"
VERDICT_TRAILER_KEY = "Verdict"
AUTHOR_TRAILER_KEY = "By"
STATUS_MOVE = "{from_status} → {to_status}"


def compose_commit_message(owner: str, record_label: str, summary: str, reason: str, trailers: list[str | None]) -> str:
    subject = f"{owner}: {record_label} — {one_line(summary)}"
    if len(subject) > SUBJECT_MAX_LENGTH:
        subject = subject[: SUBJECT_MAX_LENGTH - len(SUBJECT_ELLIPSIS)].rstrip() + SUBJECT_ELLIPSIS
    trailer_block = "\n".join(one_line(trailer) for trailer in trailers if trailer)
    return f"{subject}\n\n{reason.strip()}\n\n{trailer_block}\n"


def job_trailer() -> str:
    return f"Job: {os.environ.get('HARNESS_JOB') or 'unspecified'}"
