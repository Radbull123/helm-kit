---
id: EV-example-9001
recorded_at: 2026-03-18T17:42:30Z
recorded_by: claude-code
provenance: observed
why: The scheduler core is on main; the queue worker builds on main from here
legacy_ids: ["scheduled-export/E-021"]
bottom_line: The scheduler core is merged to main, and 14 of 14 checks passed.
criterion: "Scheduler core merged (EXM-001 + EXM-003)"
feature: [EXM-001, EXM-003]
checker: "GitHub: PR #118 state"
artifact_rev: c41d92e07
result: pass
ref: "PR #118 merged 2026-03-18T17:41:09Z; a maintainer approved; 14 of 14 checks green"
checked_at: 2026-03-18T17:42:30Z
---
<!-- Template note: `criterion` is free text here because the ledger record checks a PR, not an AC. When it checks an acceptance criterion, write its id, for example `criterion: AC-v0-1`. `feature` may be one id or a list. No body is needed. Field values may be shortened for the template; a real migration copies every field unchanged. -->
