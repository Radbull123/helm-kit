---
recorded_at: 2026-03-18T11:07:52Z
recorded_by: claude-code
provenance: user-confirmed
source: the owner
legacy_ids: ["scheduled-export/Q-12"]
question: Q-example-9001
decision: D-T-9013
status: answered
answered_by: human:owner
answered_at: 2026-03-18T00:00:00Z
---
<!-- Template note: file `outbox/example/Q-example-9001.answered.md`. The envelope (no `id`) is copied unchanged from scheduled-export Q-12 rev 2. An `escalated` file carries `escalation: E-…` instead of `decision`; a `forwarded` file (Phase 3) carries `forwarded_to` (STANDARD 6.3). An outbox file has no title line. Field values may be shortened for the template; a real migration copies every field unchanged. -->
Retry once, then tell the creator: a scheduled run that fails is retried after 15 minutes, and if the retry fails the creator is emailed the reason (D-T-9013). For EXM-005 the queue worker owns both steps; EXM-011 (the failure email) ships with v0.
