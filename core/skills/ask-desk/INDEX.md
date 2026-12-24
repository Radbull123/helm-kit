# ask-desk

| Field | Value |
|---|---|
| Version | 0.4.3 |
| Status | sandbox draft; not installed |
| Install path (`<project>` is the project root, the folder that holds `harness/` and `.harness/`) | `<project>/harness/core/skills/ask-desk/SKILL.md` |
| Owner | Helm build lead |
| Sources | STANDARD v1.16 §6.2, §6.4, §6.11, §7, §8, §10, §11 · `harness/ENTRY.md` ("Before you ask", "Ask") · this file · the rule that sub-agents never ask |
| Linked from | `team-start` ("After the report") |

## Change log
| Version | Date | Change |
|---|---|---|
| 0.1.0 | 2026-10-27 | First draft: search before asking, cite an active decision, ask with the §6.2 flags, wait without a loop, `harness qa` on an answered or corrected file |
| 0.1.1 | 2026-10-27 | Review fixes (one round): no mid-session progress block, the id goes into the session-end block; reword form for new facts on an open question; `feature --status blocked` and back to `in_progress`; read 2 searches every row, revoked never fits; pending-review citation form and `--reopen` path; marker list replaced by the harness-log pointer; `--source` added; unfiled outbox answers get `harness qa` before any fit is judged. Proof and control re-run on fresh clones with a neutral fixture |
| 0.2.0 | 2026-11-25 | REL-038: the empty-tick count of team-start's "The lead's loop" is the one wait allowed, and a blocking question stops only the work it names, so the loop goes on with the next unblocked item (helm-kit's D-T-0101). The progress block that carries the question id is written at session end or at a loop stop (helm-kit's D-T-0103). |
| 0.3.0 | 2026-12-22 | REL-104 (helm-kit's D-T-0269): a lead records its own choice with `harness decide`, and asks Helm when facts are still missing after research, for a change of what the owner agreed, when the choice touches another lead, and for security, money, irreversible data or an authorization. A checklist change is asked as P0 or P1, naming each item and the owner's decision. |
| 0.3.1 | 2026-12-22 | REL-086: read 2 finds candidate decisions with `harness search`, in every module, instead of reading `decisions/INDEX.md` whole. |
| 0.3.2 | 2026-12-22 | REL-104 (helm-kit's D-T-0269): a lead records what the owner decides in its chat; 2b points to harness-log's row for it. |
| 0.4.0 | 2026-12-22 | REL-090 (helm-kit's D-T-0273): new checklist items go in with the question, `--propose`, one per item and with no id, and such a question asks about nothing else. A rewording or a removal is a question of its own. |
| 0.4.1 | 2026-12-24 | REL-087 (helm-kit's D-T-0240): step 1 finds how a thing was done before with harness search --process, instead of reading the last progress blocks and handoffs. |
| 0.4.2 | 2026-12-24 | REL-120: what a lead discussed with the owner about its question goes into the question's thread as `--kind result`, which does not change whose turn it is. |
| 0.4.3 | 2026-12-24 | REL-109 (helm-kit's D-T-0293): the cases a lead takes to Helm stand in Helm's rules, `.claude/rules/helm-kit.md`, and no longer here. |
