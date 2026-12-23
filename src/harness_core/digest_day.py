"""One digest day, as the CLI prints it and the Control Plane reads it.

The two functions and `DayView` stay importable from here, the path the Control Plane imports. Both only read: they take no
lock, change neither the folder nor the environment, print nothing and compare no day with today, and they signal failure
by an exception or `SystemExit`. Known limits: a digest file the process may not open stops every day, as it stops
`harness status`; so does an unreadable decision record, which stops `digest_waits` only when a row with an empty Verdict
cell names it; a table row of the wrong width is left out, and `harness doctor` reports it.

It is apart from harness.py because its modules import from there; so harness.py imports it only inside `digest show`.
"""

from __future__ import annotations

from datetime import date

from harness_core.digest.models import DayView, DigestCounts, DigestDayWaits, DigestDecision
from harness_core.digest.repository import all_digests, digest_of, past_of, progress_texts
from harness_core.digest.rules import (
    day_title,
    day_window,
    lead_rows,
    listed_decisions,
    newest_open_days,
    plain_line,
    recorded_merges,
    shown_record,
    task_moves,
    waiting_decision,
    waits_on,
    write_check,
)
from harness_core.harness import feature_token_pattern
from harness_core.memory.repository import Memory

__all__ = ["DayView", "DigestDayWaits", "digest_day_view", "digest_waits"]


def digest_day_view(memory: Memory, day: date) -> DayView:
    """The day as the Control Plane shows it: the digest file's rows, the records of its window, and the features at both ends."""
    digest = digest_of(memory, day)
    digests = all_digests(memory)
    window = day_window(day, [found.day for found in digests])
    past = past_of(memory, window)
    decisions = {decision.record_id: decision for decision in memory.decisions()}
    waiting_rows = waits_on(digest, newest_open_days(digests), decisions.get)
    waiting = [waiting_decision(row, decisions[row.decision_id]) for row in waiting_rows]
    listed = listed_decisions(list(decisions.values()), window, past.restatused)
    modules = memory.modules()
    feature_token = feature_token_pattern(memory)
    actions = [action for module in modules for action in memory.module_records(module, "actions")]
    merges = recorded_merges(actions, window, feature_token, set(past.after))
    evidence_by_module = {
        module: [
            record for record in memory.module_records(module, "evidence")
            if window.recorded_by_its_end(str(record.fields.get("recorded_at") or ""))
        ]
        for module in modules
    }
    return DayView(
        day=day,
        since=window.since,
        title=day_title(day, len(listed), len(waiting)),
        summary=digest.summary,
        counts=DigestCounts(waits=len(waiting), decisions=len(listed), open_escalations=len(digest.escalations), merges=len(merges)),
        waiting=waiting,
        decisions=[DigestDecision(id=decision.record_id, line=plain_line(decision)) for decision in listed],
        moves=task_moves(past, merges, evidence_by_module),
        next=lead_rows(progress_texts(memory), day, feature_token, past.after),
        write_check=write_check(digest.owner_records),
        details=[shown_record(row) for row in digest.owner_records],
    )


def digest_waits(memory: Memory) -> list[DigestDayWaits]:
    """Every digest day with how many of its decisions still wait. No git call, and no decision read but those in empty rows."""
    digests = all_digests(memory)
    open_days = newest_open_days(digests)
    return [DigestDayWaits(day=digest.day, waits=len(waits_on(digest, open_days, memory.decision))) for digest in digests]
