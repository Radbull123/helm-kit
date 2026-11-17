---
recorded_at: 2026-03-19T10:15:00Z
recorded_by: claude-code
provenance: observed
why: D-T-9013 says the creator is emailed when a run fails twice, so the example team needs a failure email in v0 alongside the success one.
source: decisions/D-T-9013.md
legacy_ids: []
feature: EXM-011
decision: D-T-9013
---
Helm added EXM-011 (the email a creator gets when a run fails twice) to iteration `v0` in `roadmap.json`. D-T-9013 retries once and then tells the creator, so the notifier needs a failure message next to the download-link message.

<!-- Template note: illustrative, not a real record. This file is `outbox/example/EXM-011.delegated.md`. The envelope has no `id`: the file name is its key (STANDARD 6.3). A warning note and a correction are further files, shown below. -->

## Warning note · file `outbox/example/W-9001.warning.md`

```yaml
---
recorded_at: 2026-03-19T09:30:00Z
recorded_by: claude-code
provenance: observed
legacy_ids: []
warning: W-9001
level: warn
---
```

`runReport` aborts after 60 seconds (K-9010), so a large report fails at every retry once the queue worker calls it unchanged. Give the worker its own timeout before EXM-005 closes.

## Correction · file `outbox/example/D-CTO-9002.corrected.md`

<!-- Template note: illustrative, fixture ids. Written after a digest `clarify`; a `no`, or any move of an `active` decision to `revoked` or `superseded`, writes the same file. -->

```yaml
---
recorded_at: 2026-03-20T08:00:00Z
recorded_by: claude-code
provenance: user-confirmed
legacy_ids: []
question: Q-example-9012
decision: D-T-9024
replaces: D-CTO-9002
change: superseded
answered_by: human:owner
answered_at: 2026-03-20T08:00:00Z
---
```

D-CTO-9002 is superseded by D-T-9024: the "Export now" download also names its file with the report id and the run's UTC time, from v1. Plan the v1 download with the same naming.
