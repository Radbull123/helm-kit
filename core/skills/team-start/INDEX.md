# team-start

| Field | Value |
|---|---|
| Version | 1.6.2 |
| Status | installed |
| Install path (`<project>` is the project root, the folder that holds `harness/` and `.harness/`) | `<project>/harness/core/skills/team-start/SKILL.md` (with `review-step-before-pr.md`) |
| Owner | Helm build lead |
| Sources | STANDARD v1.15 §11 · `harness/ENTRY.md` ("Before you work on a module") |

## Change log
| Version | Date | Change |
|---|---|---|
| 1.0.0 | before 2026-11-04 | Earlier history, not versioned: this INDEX did not exist until 1.2.0. |
| 1.1.0 | 2026-11-04 | "Questions go up the chain" names the `ask-desk` skill. |
| 1.2.0 | 2026-11-04 | "Attack the premise" bullet in "How a lead works", and the "two fixes failed" line points to it. |
| 1.3.0 | 2026-11-25 | REL-038 (helm-kit's D-T-0101): new section "The lead's loop": one self-paced loop per lead session, its delays, the empty-tick count and the full stop after 3 empty ticks in a row, the one message to Helm, the wake (a woken lead also reads the row or file the message names), and one permission class for Helm and every lead. Resume mode keeps the same loop with the count at 0, and a loop stopped before the compaction stays stopped. "Pick the next feature" step 3 goes on with other work instead of waiting. The block at each stop follows helm-kit's D-T-0103. |
| 1.4.0 | 2026-12-22 | REL-024 (helm-kit's D-T-0037, D-T-0046): new section "Plan the work as a graph": when a lead takes up an iteration or adds features, it records each real dependency and parallel pair through `harness feature … --depends-on / --parallel-with --why`: in `--add` for a new feature, and for one that exists under a live decision that names it, asked of Helm with `harness ask` when none does; never `decide`, never in `roadmap.json`. The first report, later ticks and Each tick item 2 reach it. Up to three runs work at once (a waiting run does not count), and the ready rule picks the next. |
| 1.5.0 | 2026-12-22 | REL-104 (helm-kit's D-T-0269): when no decision names a link of an existing feature, the lead records its own (`ask-desk` 2b) and asks Helm only its exceptions (2c). |
| 1.6.0 | 2026-12-22 | REL-086: "Starting the session": a lead starts with `claude --agent helm:lead`; a plain session that loads the skill still leads. |
| 1.6.1 | 2026-12-23 | REL-114 (helm-kit's D-T-0296): "The lead's loop" says what a scheduled job is for, and a job for one check at a set time may stay after the loop stops. |
| 1.6.2 | 2026-12-23 | REL-109 (helm-kit's D-T-0293): who asks whom stands in Helm's rules, `.claude/rules/helm-kit.md`; the bullet on questions only names `ask-desk`. The ready rule: a `pending` feature is ready only when the owner has agreed to it. A job's turn is a tick too. |
