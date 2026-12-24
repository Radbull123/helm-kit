# helm-tick

| Field | Value |
|---|---|
| Version | 1.1.2 |
| Status | installed |
| Install path | `<project>/harness/core/skills/helm-tick/SKILL.md` (linked from `<project>/.claude/skills/helm-tick`; `<project>` is the project root, the folder that holds `harness/` and `.harness/`) |
| Owner | Helm (helm module) |
| Sources | helm-ritual 1.3.0 Loop and default policy |

## Change log
| Version | Date | Change |
|---|---|---|
| 1.0.0 | 2026-12-15 | REL-066 (helm-kit's D-T-0183): one tick of Helm's loop, `/loop /helm:helm-tick`. A guard that runs helm-ritual instead after an unanswered SessionStart line; the tick's order, each step pointing at the helm-ritual step that holds its commands; the digest, fetch and session-name checks, moved from helm-ritual. |
| 1.0.1 | 2026-12-22 | REL-086: the description names no launcher variable; status is read the same way at a start and on a tick. |
| 1.0.2 | 2026-12-22 | REL-087: a tick never runs start step 6a, the sweep. |
| 1.1.0 | 2026-12-22 | REL-093: the daily digest's build takes `--bottom-line`, the day in 1-3 sentences, which the digest page shows as the day's summary. |
| 1.1.1 | 2026-12-23 | REL-114 (helm-kit's D-T-0296): a tick's end schedules no wakeup once the owner stopped the loop. |
| 1.1.2 | 2026-12-24 | REL-087 (helm-kit's D-T-0226): a question that step 1 sends straight to step 7 gets no P2/P3 default on a tick. |
