# helm-ritual

| Field | Value |
|---|---|
| Version | 1.1.0 |
| Status | installed |
| Install path | `<project>/harness/core/skills/helm-ritual/SKILL.md` (linked from `<project>/.claude/skills/helm-ritual`; `<project>` is the project root, the folder that holds `harness/` and `.harness/`) |
| Owner | Helm (helm module) |
| Sources | the P2/P3 default · the control plane · this file · the source fetch step |

## Change log
| Version | Date | Change |
|---|---|---|
| 1.0.0 | before 2026-11-11 | Start ritual, per-question ritual, loop and default policy, binding rule, relay step. Earlier changes are in the git history, not listed here |
| 1.1.0 | 2026-11-11 | Start step 8: fetch the configured sources (Gmail and Slack built in, others from intake's profile) with the intake agent (`--since last`), then parse the sources in sequence with every attachment, and route the rows. Loop: run it when the oldest cursor is 4 h old or more, and on the first tick after 08:30. |
