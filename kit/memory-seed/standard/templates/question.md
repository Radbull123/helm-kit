---
id: Q-example-9004
recorded_at: 2026-03-18T11:07:52Z
recorded_by: claude-code
provenance: user-confirmed
source: "chat 2026-03-18; `main`"
legacy_ids: ["scheduled-export/Q-9", "notes-Q7"]
bottom_line: Should Export now retry like a scheduled run? The team would show the error at once; the owner has answered in part.
from: example
to: architecture
module: example
scope: module
category: architecture
tags: [retry, export-now]
kind: decision
priority: P2
blocking: true
feature: v1
status: partial
---
# Q-example-9004 · Same retry rule for Export now?

<!-- Template note: the ledger record has no options or recommendation. "Options the team sees", "What the team would do" and `tags` are written for this template to show the format. A `partial` question lives in `inbox/helm/`. Field values may be shortened for the template; a real migration copies every field unchanged. -->

## Context
v1 adds an "Export now" button next to scheduled runs. v0 retries a failed scheduled run once after 15 minutes and then emails the creator (D-T-9013). The question asks whether a manual export follows the same rule. A person is watching the page when they click the button, so an email a quarter of an hour later may be the wrong answer. On `main`, the report page calls `runReport` directly and shows its error in the page (K-9008). The case where the person leaves the page is the part still open.

## Question
Same retry rule for Export now?

## Options the team sees
- **A. Export now follows D-T-9013: retry once, then email.** Pro: one rule for every export. Con: the person who clicked may have left long before the email arrives.
- **B. Export now shows the error at once and never retries.** Pro: instant feedback, and the person can click again. Con: two rules for the creator to learn.

## What the team would do
B, because a person is present to try again. D-T-9013 stays the rule for scheduled runs only, and the v1 button reuses the page's existing error display.

## Already checked
- K-9008: the report page calls `runReport` directly and shows the error in the page.
- D-T-9013 (scheduled runs retry once, then email) · D-T-9005 (each run writes a new file, so a repeated click is safe).
- `principles.md`: none on retries. `modules/example/qa.md`: no entry on manual exports.

## Partial answer
- 2026-03-19 · human:owner · A manual export is for someone who is waiting, so it shows the error at once. Whether it may also retry in the background is still open.
