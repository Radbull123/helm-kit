---
name: helm-tick
description: Use in the Helm session only (session name helm) - on each tick of Helm's loop, `/loop /helm:helm-tick`. Not at a new session, a resume or after a compaction (helm-ritual runs whole there), not for a team session (team-start, ask-desk), nor for a sub-agent.
---

# Helm tick

One tick of Helm's loop: its order, the checks only a tick runs, and the helm-ritual step or section that holds each command. helm-ritual runs whole at every new session, resume, `/clear` and compaction, the only events that empty the context, so its text is in this conversation: take every command form, author string and refusal from it as written, never from memory.

## Guard
0. If a SessionStart line has come since helm-ritual last ran whole in this conversation, or it never ran, invoke `helm:helm-ritual` instead of this tick; its start ritual re-arms this loop. A SessionStart line that helm-ritual already answered does not trigger this.
- Paths (`<project>`, `<memory>`, `<state>`), the answer binding rule, the never-default list and Rules for every write are helm-ritual's and hold on every tick: records through the CLI only, with `--why` on every write and `HARNESS_JOB=helm-ritual`.

## Each tick, in this order
1. **Answered escalations:** start step 3.
2. **Digest verdicts** the owner typed since the last digest, and the release of a held P2/P3 default: start step 4.
3. **Echo control-plane writes** from the cursor: start step 4a.
4. **Status:** `harness status <m> --quiet` for every module folder under `modules/`, one call each: start step 5. Never step 5a or 6a on a tick.
5. **Inbox:** read `inbox/helm/`, every open or partial question, oldest first: start step 6.
6. **Fetch:** run start step 7 (fetch and parse the sources) when the oldest `Last fetch at` in `LAST-FETCH.md` is 4 hours old or more, and always on the first tick after 08:30 local time. Never start a second run while one is still running. While it runs in the background, go on with step 7 below (start step 7, sub-step 2).
7. **Per-question ritual** (helm-ritual § Per-question ritual), one question at a time, claimed questions first, then the inbox:
   - claim: step 1;
   - P2/P3 default before everything else, except a question that step 1 sends straight to step 7, only in a module with the sweep marker: step 1a, then stop; steps 2 to 8 do not apply;
   - check the desk: step 2;
   - re-read the dossiers from disk: step 3;
   - active precedents: step 4;
   - the architecture adviser, sent exactly three things: step 5;
   - all four flags true and confidence high: `decide`, then `answer`, step 6; confidence less than high: ask the owner directly, with `asked_at` (§ What Helm shows the owner);
   - any flag false: `escalate`, then show it under the binding rule, with `asked_at`, step 7;
   - archive: step 8;
   - a question that blocks a Helm phase: a Helm answer is held `partial`, a P2/P3 default is held (the paragraph after step 8).
8. **Direct asks** with no owner answer for 4 hours: check the never-default list first, then the 4-hour default with its exact author string (§ Loop and default policy).
9. **Digest:** run `harness digest build --why "<daily digest | early: N pending>" --bottom-line "<the day in 1-3 sentences>"` when there is no `digest/<today>.md` and local time is 08:30 or later, or when 10 or more pending-review decisions are not yet in any digest. Then show the owner the file path, the pending rows, the Confirmed-unchanged lines and every flagged row of the Owner records table (a channel that is not `helm-chat`, `relayed` or `control-pane`, or a pane write with no channel trailer). If the owner says they did not make the write, record their veto as in start step 4a.
10. **Session names:** run `python3 -I <project>/harness/bin/session_names_check.py` (read-only). Exit 2 means two live sessions share a name: show the owner the `DUPLICATE` lines and address those sessions by full sessionId until one is renamed. Exit 1 means stale registry entries only: note them, and never send to them.
11. **Wake leads** (§ Loop and default policy, Wake leads): each module whose `outbox/<m>/` holds an `answered` or `corrected` file with no `## <key> ·` block in `modules/<m>/qa.md`, at most one message each, addressed by the full session UUID of its last progress block through `lead_address.py`. Skip a lead that told Helm "owner stopped my loop", until that lead or the owner says its loop runs again.
12. **Report** to the owner: each default recorded, each lead that told Helm it stopped its loop with each blocked item and what would unblock it, each lead woken, and each lead the owner stopped (§ Loop and default policy, Stopped leads).

## End
13. End the tick as helm-ritual § Loop and default policy says under its loop line: when a tick ends, `ScheduleWakeup` at 3300 s, unless the owner stopped the loop, with the prompt `/loop /helm:helm-tick` and its fallbacks, the idle line, and never `stop: true`. Hand off as § Before you stop says.

<profile override_path="profile.md">
This skill states the defaults. That file, if it exists, inherits them and may replace any of
them. Read it before you act. Where it speaks about something this skill also covers, it wins.
Where it is silent, this skill still governs. The lines this tick points at are helm-ritual's, so
helm-ritual's profile governs them, and what no profile overrides there (the start ritual's read
order, the answer binding rule, the relay step, the never-default list) holds here too.
</profile>
