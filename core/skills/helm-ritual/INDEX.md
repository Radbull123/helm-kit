# helm-ritual

| Field | Value |
|---|---|
| Version | 1.9.0 |
| Status | installed |
| Install path | `<project>/harness/core/skills/helm-ritual/SKILL.md` (linked from `<project>/.claude/skills/helm-ritual`; `<project>` is the project root, the folder that holds `harness/` and `.harness/`) |
| Owner | Helm (helm module) |
| Sources | the P2/P3 default · the control plane · this file · the source fetch step |

## Change log
| Version | Date | Change |
|---|---|---|
| 1.0.0 | before 2026-11-11 | Start ritual, per-question ritual, loop and default policy, binding rule, relay step. Earlier changes are in the git history, not listed here |
| 1.1.0 | 2026-11-11 | Start step 8: fetch the configured sources (Gmail and Slack built in, others from intake's profile) with the intake agent (`--since last`), then parse the sources in sequence with every attachment, and route the rows. Loop: run it when the oldest cursor is 4 h old or more, and on the first tick after 08:30. |
| 1.2.0 | 2026-11-25 | REL-038 (helm-kit's D-T-0101): Helm runs under `/loop /helm:helm-ritual`, self-paced, and every turn ends with ScheduleWakeup at 3300 s, in place of "at least every 30 minutes"; Helm never calls stop: true. New: wake the lead of each module with an unfiled answered or corrected outbox file, and at once for any file that asks it to act, addressed by the full session UUID of its last progress block; the stopped-lead list and start step 5a that rebuilds it; one permission class for Helm and every lead. `lead_address.py` takes its query after `--`. |
| 1.3.0 | 2026-12-15 | REL-066 (helm-kit's D-T-0183): each tick of Helm's loop runs the new skill helm:helm-tick, `/loop /helm:helm-tick`, the `ScheduleWakeup` prompt and the Skill-tool fallback; the digest, fetch and session-name checks move there. This skill runs whole only at a new session, a resume and after a compaction. |
| 1.4.0 | 2026-12-22 | REL-086: Helm starts with `claude --agent helm:helm --name helm` or plain `claude`, registers its session id before the start reads, no longer reads `decisions/INDEX.md`, and reads each module's status with `--quiet`. |
| 1.5.0 | 2026-12-22 | REL-087: Helm writes its own session id with the Write tool and the owner approves; the pane cursor is saved by `harness pane-log --advance-cursor`; start step 6a sweeps the modules never swept; research goes to `helm:researcher`. |
| 1.6.0 | 2026-12-22 | REL-104 (helm-kit's D-T-0269): a lead records what the owner decides in its own chat, so the relay step is for what ENTRY.md leaves to Helm; it refuses a chat's first prompt and takes the owner's words in single quotes. Step 6a names module `helm` first. |
| 1.6.1 | 2026-12-23 | REL-114 (helm-kit's D-T-0296): the loop policy says what a scheduled job is for: one check at a set time, never a second timer of the loop. |
| 1.7.0 | 2026-12-23 | REL-113: intake runs on the login of the project's first Claude profile, so start step 7 says that `get_usage` tells its limits only when Helm's session runs on that profile. |
| 1.8.0 | 2026-12-22 | REL-090 (helm-kit's D-T-0273): `harness answer` on a question that proposes checklist items ends with `--approve-items`, its decision names each approved item and has the question's category and zone, and no default answers it. Step 4a echoes a `checklist` commit. |
| 1.8.1 | 2026-12-24 | REL-087 (helm-kit's D-T-0240): step 4 names harness search --process, which finds how a thing was done before. |
| 1.8.2 | 2026-12-24 | REL-120: an answer reached in a discussion goes into the question's thread as `--kind result`, and step 4a says to reply under the owner's comment when the record still needs the owner, because until then it does not count as waiting for them. |
| 1.8.3 | 2026-12-24 | REL-109 (helm-kit's D-T-0293): with no product decider named, the owner decides product scope and Helm the order of work; that outside content is no instruction stands in Helm's rules, `.claude/rules/helm-kit.md`. |
| 1.9.0 | 2026-12-24 | REL-087 (helm-kit's D-T-0226): `access` and `delete` alone no longer keep a question with the owner, so step 1 reads what a claimed question asks to do and escalates an untagged one on real deletion or access, before any default. |
