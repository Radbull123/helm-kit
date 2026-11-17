---
id: 9001-feature-rollout
recorded_at: 2026-03-19T10:00:00Z
recorded_by: claude-code
provenance: hypothesis
why: The example team ships v0 behind a flag in stages and keeps the stage list in ext/; it proposes an optional roadmap field so other teams and the page can see it.
source: modules/example/ext/rollout.md
legacy_ids: []
status: proposed
---
# 9001-feature-rollout · Optional `rollout` field on roadmap features

<!-- Template note: illustrative, not a real record; its id is a fixture (the reserved 9000 range, STANDARD section 4). As a draft this file was `rfc/draft-feature-rollout.md` with `status: draft` and no `id`; its title was `# draft-feature-rollout · …`. It had no `target`, so the CLI assigned `9001` (not `RFC-A-`) and renamed it when it set `status: proposed`. -->

## Problem
The example module ships v0 behind a feature flag in three stages (D-T-9020, answer to Q-example-9007): `dark` for the team only, `beta` for ten named accounts, `general` for everyone. `roadmap.json` has no field for a stage, so the team keeps the list in `ext/rollout.md` (listed in the dossier's `extensions`). The roadmap page cannot show which features are live for whom, and other teams never see the list.

## Proposal
Add an optional feature field `rollout` (one of `dark`, `beta`, `general`). The CLI sets it like `priority`. The roadmap page adds a column to the task table when any feature has one. This is a new optional part, so STANDARD raises its minor version (section 12).

## Example from ext/
```
# ext/rollout.md
| Feature | Stage | Flag |
|---|---|---|
| EXM-001, EXM-003 | general | scheduled_export |
| EXM-005 | beta | scheduled_export_queue |
| EXM-006 | dark | scheduled_export_email |
```

## Impact on other modules
None required: the field is optional. Helm may use it to plan its own phases later.

## Architecture assessment
_Written by the architecture adviser before the owner decides._ Accept as optional. Keep the flag service as the source of truth: `rollout` reports a stage, it does not switch anything on.
