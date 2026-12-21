---
id: W-9001
recorded_at: 2026-03-19T09:30:00Z
recorded_by: claude-code
provenance: observed
why: EXM-005 runs reports from the queue worker; K-9010 says a run past 60 seconds is aborted and leaves no file, so a large report would fail at every retry.
source: modules/example/domain/flow-scheduled-export-run.md#K-9010
legacy_ids: []
bottom_line: A report past 60 seconds is aborted and leaves no file, so a large report would fail at every retry.
modules: [example]
feature: EXM-005
level: warn
status: open
decision: null
---
# W-9001 · Large reports hit the 60-second limit

<!-- Template note: illustrative, not a real record. Helm also writes `outbox/example/W-9001.warning.md` (see outbox-note.md). -->

## Finding
`runReport` aborts after 60 seconds and leaves no partial result (K-9010). EXM-005 calls it from the queue worker unchanged, so a report that needs longer fails, is retried once, fails again and reaches its creator as a failed export, although nothing is wrong with the schedule (AC-v0-6).

## Evidence
- [K-9010](../modules/example/domain/flow-scheduled-export-run.md#K-9010) (observed at `e26f84d01`)
- D-T-9013: a failed scheduled run is retried once, then its creator is emailed the reason.

## Suggested action
Give the queue worker its own timeout, for example 10 minutes, before EXM-005 closes. If the owner rejects this warning, Helm records a D-T with `category: risk-accepted` and a `revisit_when`.
