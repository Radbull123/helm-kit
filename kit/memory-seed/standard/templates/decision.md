---
id: D-T-9013
recorded_at: 2026-03-18T11:07:52Z
recorded_by: claude-code
provenance: user-confirmed
source: chat 2026-03-18, answer to Q-12
legacy_ids: ["scheduled-export/D-014"]
bottom_line: A failed scheduled run retries once, then emails the creator; a manual export shows the error at once.
question: Q-example-9001
modules: [example]
scope: module
category: architecture
desk: owner
decided_by: human:owner
status: active
precedents: []
supersedes: []
superseded_by: []
criteria: null
# criteria on an answer by precedent (section 8): {precedent_same_scope: true, no_material_difference: true, outside_forbidden_zones: true, precedent_active: true}
tags: [retry, notification, failure]
revisit_when: null
---
# D-T-9013 · A failed scheduled run is retried once, then reported

<!-- Template note: the ledger record has no category or tags (migration defaults leave them empty); the values above show the format. `criteria` is null for an owner decision. `revisit_when` is required only when category is risk-accepted. Field values may be shortened for the template; a real migration copies every field unchanged. -->

## Context
v0 starts each schedule from the job queue (D-T-9019). A run can fail for reasons the team cannot predict: the data source is down, the report is too large, the creator lost access to it. This decision settles what the creator sees when that happens.
Source: chat 2026-03-18, answer to scheduled-export Q-12.

## Question
When a scheduled run fails, does v0 retry, tell the creator, or only write a log line?

## Decision
Retry once after 15 minutes; if the retry fails too, email the creator the reason. A run is never dropped without a message.

## Why
Owner decision; it rests on no precedent. One retry covers a short outage without piling up load, and the email means nobody waits for a file that is not coming.

## Differences from precedents
None: no precedent was used.

## Consequences
- EXM-005: the queue worker retries once, then hands the failure to the notifier (AC-v0-3).
- EXM-011 (the failure email) is added to v0.
