# ask-desk

| Field | Value |
|---|---|
| Version | 0.1.1 |
| Status | sandbox draft; not installed |
| Install path (`<project>` is the project root, the folder that holds `harness/` and `.harness/`) | `<project>/harness/core/skills/ask-desk/SKILL.md` |
| Owner | Helm build lead |
| Sources | STANDARD v1.2 §6.2, §6.4, §6.11, §7, §8, §10, §11 · `harness/ENTRY.md` ("Before you ask", "Ask") · this file · the rule that sub-agents never ask |
| Linked from | `team-start` ("After the report") |

## Change log
| Version | Date | Change |
|---|---|---|
| 0.1.0 | 2026-10-27 | First draft: search before asking, cite an active decision, ask with the §6.2 flags, wait without a loop, `harness qa` on an answered or corrected file |
| 0.1.1 | 2026-10-27 | Review fixes (one round): no mid-session progress block, the id goes into the session-end block; reword form for new facts on an open question; `feature --status blocked` and back to `in_progress`; read 2 searches every row, revoked never fits; pending-review citation form and `--reopen` path; marker list replaced by the harness-log pointer; `--source` added; unfiled outbox answers get `harness qa` before any fit is judged. Proof and control re-run on fresh clones with a neutral fixture |
