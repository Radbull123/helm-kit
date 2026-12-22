---
module: example
schema_version: "<STANDARD.md's schema_version>"
team: example
owner: human:owner
status: active
updated: 2026-03-19
extensions:
  - path: ext/v0-test-cases.md
    description: v0 test cases S01–S18, approved in Q-example-9006.
  - path: ext/rollout.md
    description: v0 rollout stages (dark, beta, general) and the features each covers.
contracts:
  - src/lib/export-scheduler.ts
  - src/modules/reports/types/report-definition.ts
---
# example · dossier

<!-- Template note: no ext/ file exists yet; the extensions entries show the format (`ext/rollout.md` is the file the RFC template cites). Contract paths checked on the repository's main e26f84d01. The schema_version is the one in STANDARD.md's front matter; helm-kit install --module writes it for a new module. -->

The example module holds report schedules, their runs, and the CSV files the runs write. Today it builds the scheduled export: a creator picks a frequency and a time for a saved report, a queue worker runs it, and the creator gets an emailed link to the file. Its borders: report definitions and data sources belong to the reporting core team, and email delivery to the notifications team (D-T-9007).

## Files
- [Domain index](domain/INDEX.md)
- [Roadmap](roadmap.json)
- [Answered questions](qa.md)
- [Progress](progress.md)

## Constraints
- Reuse the job queue `main` already has; v0 adds no new infrastructure. (owner, 2026-03-18; D-T-9019)
- v0 exports CSV only; other file formats wait for a later iteration. (owner, 2026-03-10; D-T-9001)
- An export file is never stored where the public can read it. (owner, 2026-03-18; D-T-9021)

## Sources
- Scheduled export roadmap: <link to the roadmap page>
- Scheduled export notebook: <link to the notebook>
- Planning meeting notes: `<meeting dump>/transcript.md#00:07:05`
- `archive/tasks/scheduled-export/task.json` (constraints and sources at migration)
