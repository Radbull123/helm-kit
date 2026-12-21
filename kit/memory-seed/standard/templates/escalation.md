---
id: E-9001
recorded_at: 2026-03-19T09:00:00Z
recorded_by: claude-code
provenance: observed
why: Q-example-9005 asks who may open an export file, which is access control, a forbidden zone, so Helm may not answer it alone.
source: inbox/helm/processing/Q-example-9005.md
legacy_ids: []
bottom_line: Who may open the emailed download link is access control, so the owner decides; the recommendation is A, a link that needs a sign-in.
question: Q-example-9005
desk: architecture
modules: [example]
blocking: [example]
reason: forbidden-zone:security
status: open
decision: null
---
# E-9001 · Does the emailed download link need a sign-in?

<!-- Template note: illustrative, not a real record -->

## Question
Should the emailed download link open the file for anyone who holds it, or only for a signed-in person who may open the report?

## Context
v0 emails the creator a link to a file in private storage (D-T-9016, D-T-9021) that expires after 7 days (D-T-9017). A link that works without a sign-in is a bearer token: whoever gets the email can read the data. The question decides who may open a file, so it touches zone `security` (STANDARD section 9) and goes to the owner.

## Options
- **A. The link requires a sign-in, and the viewer must be able to open the report.** Pro: access follows the report's own permissions. Con: a creator who forwards the email to someone without access sends them to a login page.
- **B. The link is signed and works without a sign-in until it expires.** Pro: easy to forward to a recipient. Con: anyone with the link can read the data, and it cannot be revoked before it expires.

## Recommendation
A. In v0 the only recipient is the creator, who can sign in, and A keeps the report's permissions as the single rule. Offer B later as a per-schedule choice, once iteration v1 adds recipients and the owner has decided. Links: D-T-9016, D-T-9017, D-T-9021.

## Owner's answer
_Open._
