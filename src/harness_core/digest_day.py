"""One digest day, as the CLI prints it and the Control Plane reads it.

The two functions and `DayView` stay importable from here, the path the Control Plane imports. Both only read: they take no
lock, change neither the folder nor the environment, print nothing and compare no day with today, and they signal failure
by an exception or `SystemExit`. Known limits: a digest file the process may not open stops every day, as it stops
`harness status`; so does an unreadable decision record, which stops `digest_waits` only when a row with an empty Verdict
cell names it; a table row of the wrong width is left out, and `harness doctor` reports it.

It is apart from harness.py because it needs pydantic, and the CLI starts without it.
"""

from __future__ import annotations

from harness_core.digest.models import DayView, DigestDayWaits
from harness_core.digest.repository import all_digests
from harness_core.digest.rules import newest_open_days, waits_on
from harness_core.harness import Memory

__all__ = ["DayView", "DigestDayWaits", "digest_waits"]


def digest_waits(memory: Memory) -> list[DigestDayWaits]:
    """Every digest day with how many of its decisions still wait. No git call, and no decision read but those in empty rows."""
    digests = all_digests(memory)
    open_days = newest_open_days(digests)
    return [DigestDayWaits(day=digest.day, waits=len(waits_on(digest, open_days, memory.decision))) for digest in digests]
