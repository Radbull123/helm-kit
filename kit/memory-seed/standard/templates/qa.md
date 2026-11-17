# example · answered questions

Append-only. The module team appends one block through the CLI when it reads an `answered` or `corrected` outbox file.

## Q-example-9001 · 2026-03-18T00:00:00Z
- **Question:** When a scheduled run fails, does v0 retry, tell the creator, or only write a log line?
- **Answer:** Retry once after 15 minutes, then email the creator the reason; a run is never dropped silently.
- **Decision:** D-T-9013
- **Answered by:** human:owner

<!-- Template note: illustrative corrected block with fixture ids; it follows `outbox/example/D-CTO-9002.corrected.md`. -->

## D-CTO-9002 · 2026-03-20
- **Question:** Q-example-9012: Does every export file name include the report id and the run's UTC time?
- **Answer:** Yes, and the "Export now" download too, from v1.
- **Decision:** D-T-9024
- **Replaces:** D-CTO-9002 (superseded, digest `clarify`)
- **Answered by:** human:owner

<!-- Template note: Q-example-9006 was answered before this standard and has no decision; only such migrated answers may say `none (pre-standard)`. -->

## Q-example-9006 · 2026-03-18T12:04:12Z
- **Question:** Approve the v0 test cases S01–S18?
- **Answer:** Approved: S01–S18 are the v0 test cases.
- **Decision:** none (pre-standard)
- **Answered by:** human:owner
