---
name: team-start
description: Use when a session starts, resumes or picks up work on a module in the project's memory, before touching its code - "start work on billing", "continue the billing work", "pick up <module>", "resume <module>", "where did we leave <module>", "what's next for <module>" - or when a lead hands a team session a module name and a memory root. Not for a run driven by an issue-tracker ticket (use the project's ticket workflow).
---

# Team start

A team session for module `<m>` starts from the memory, not from its own memory, an old chat or a ledger. STANDARD §11 fixes the order: dossier → last progress block → `roadmap.json` → outbox (every kind) → baseline check.

**Not for:** a run driven by an issue-tracker ticket (use the project's ticket workflow).

**Starting the session.** Start a lead from the project folder with `claude --agent helm:lead`; `claude --resume <id>` keeps the agent. A plain `claude` session that loads this skill leads in the same way.

## Inputs
- `<m>`: the module named in the request (for example `billing`).
- `<root>`: the memory root. Default: the project's memory folder (`harness status` prints its name); a brief may name another (a fixture, a dry-run clone).
- `<project>` is the project root, the folder that holds `harness/` and `.harness/`; `<memory>` is its memory folder, `<project>/<name>` (`harness status` prints the name); `<state>` is its state folder: `state_dir` in `<project>/.harness/project.json`, else `<project>/.harness/state`.
- **Live or dry run, decided before read 1.** `<root>` is that default memory folder: a live run. Any other root: a dry run. A dry run writes no file anywhere: not in `<root>`, the scratchpad, `/tmp` or home; no `>`, `>>` or `tee` into a file. Command output stays in the report. It stops after the report.
- Until the report is out, read only inside `<root>`.
- If `<root>/modules/<m>/dossier.md` does not exist, say so and fall back to `harness/ENTRY.md` ("Before you work on a module", step 3): run `<project>/harness/bin/harness status <m>` with the name you were given; a name that is no module is refused, and the refusal lists the modules. If no module holds the work, ask your lead.

## The five reads
One tool call per read, in this order. Send each read alone and wait for its result before the next. Never batch two reads in one call, never send them as parallel calls, and never reorder them: the order is the contract, and a batched or parallel read hides it. Inside read 4 only, the outbox files may be read together.

| # | Read (paths under `<root>`) | Take from it |
|---|---|---|
| 1 | `modules/<m>/dossier.md` | The scope paragraph. The constraints. The baseline command: the Constraints line that starts `Baseline check:` |
| 2 | The last block of `modules/<m>/progress.md`: from the last `## ` heading to the end | Date, session name, `Next:`, `Blockers:`, `Open risks:`. Earlier blocks are history; never take their `Next:` |
| 3 | `modules/<m>/roadmap.json` | The current iteration: the first one, in array order, with a feature that is not `done`. Its `goal` and `done_when`. Each open feature's `status`, `priority`, `depends_on`, `decision_refs` |
| 4 | `outbox/<m>/`: list it, read every file, then look up `modules/<m>/qa.md` | Kind = the part before `.md` (`answered`, `corrected`, `warning`, `delegated`, `escalated`, `forwarded`). An `answered` or `corrected` file is new when `qa.md` has no `## <key> ·` block for it. For each `corrected` file, find the features whose `decision_refs` hold its `replaces` id |
| 5 | Baseline check: the dossier's command; if it names none, `<project>/harness/bin/harness status <m>` | Exit code and the result line. A failure goes in the report; it does not stop it |

**Where the baseline runs:** where the dossier says, else from `<root>`. The harness CLI is the one exception: it runs by its absolute path from anywhere.

**Baseline in a dry run:** read the command first (the script it runs, if any). Run it only if it is read-only: it writes no file, record or database and starts nothing. Otherwise report `skipped (dry run)`. Point the command at the copy: put the variable that names the root in front of it. For the harness CLI that is `HARNESS_MEMORY_ROOT=<root> <project>/harness/bin/harness status <m>`; without it the CLI reads the live memory.

## Pick the next feature
After read 5, look up the inbox: `inbox/helm/` and `inbox/helm/processing/`. A question blocks a feature when its file has `blocking: true`, a `status` other than `answered`, and a `feature` that names the feature or its iteration. The last block's `Blockers:` line points at questions to check; one counts only when its file meets this rule.

A feature is **ready** when it is not `done`, its `status` is not `blocked`, every id in its `depends_on` is `done`, and no open question blocks it.

1. The candidate is the last block's `Next:`, if `roadmap.json` has it and it is ready.
2. Otherwise, take the ready feature of the current iteration with the smallest `priority` number (1 runs first).
3. If none is ready, say so, list the blockers, and go on with the other work of The lead's loop below.

## The report
Print this block, every line, in this order. An empty line says `none`. Corrections and warnings come first in the outbox.

```
TEAM START · <m> · <root> · <live | dry run>
Scope: <the dossier scope, one sentence>
Last session: <date> · <session name> · Next: <id> · Blockers: <ids> · Open risks: <text>
Iteration: <id> · <goal> · Done when: <done_when>
Open features: <id> <status> p<priority>; …
Outbox, corrections: <old D> → <new D> (<change>): <what changed>; affects <feature ids>
Outbox, warnings: <W-id> <level>: <finding>
Outbox, answers: <Q-id> → <D-id>: <what it means>
Outbox, delegations: <feature id>: <what Helm added>
Outbox, escalated or forwarded: <Q-id>: <status>
Baseline: `<command>` → <ok | FAIL | skipped (dry run)> (<result line>)
Next feature: <id> · <title>
Blocked by: <Q-id>: <the question>
Names: branch <id>-<slug> · PR title "<id>: <title>" · session <id>-<slug>
To record: <qa.md blocks for new answered and corrected files; status changes; other follow-ups>
```

## After a compaction (resume mode)
When the session start context says "Automatic compaction under the hand-off rule just ran", you are a lead resuming its loop, not starting fresh.

- Run the five reads and print the report as above: the memory, not your summary, says where the module stands.
- Then read the handoff the start context names, in full. It holds your loop and its next step.
- Take that next step instead of "Pick the next feature", while its feature is still ready by the rule above. If it is not, pick the next feature as usual and say why in the report.
- Do not ask the owner whether to continue.
- Keep the same loop; start no second one. Start the empty-tick count at 0. End that tick as The lead's loop says.
- If your loop was stopped when the compaction ran (on its empty ticks, or by the owner), the compaction does not restart it. That includes an idle compaction of a stopped session, whose next turn still reads "resume the loop you were in". Look at your outbox. Restart only if it shows work and the owner did not stop the loop; otherwise stay stopped.

## Naming convention
- The feature id goes in every name: branch `<feature-id>-<slug>` (example `PROJ-042-writers`), PR title `<feature-id>: <title>`, session name `<feature-id>-<slug>`. The slug is 1–3 kebab words from the feature title.
- The session name is also the `<session name>` in this session's progress block heading.
- Before you name a new session or fork, run `python3 -I <project>/harness/bin/session_names_check.py`; pick a name it does not list, because a name shared by two live sessions misroutes messages.
- One feature per branch. If the repository's checks want an issue-tracker ticket in the PR title or body, add it there too.
  > *Profile section **Values** says whether they do (`ticket_in_pr`).*

## After the report
- **Dry run:** write no file anywhere, run nothing more, and stop here.
- A correction wins. Work to the new decision, even when `decision_refs` still lists the old one. Do not edit `decision_refs` by hand: list it under To record.
- Each new `answered` or `corrected` file gets its `qa.md` block through the CLI, never by hand: `harness qa <m> <Q-id or old D-id>`.
- A feature status change (`pending → in_progress`, `→ blocked`) goes through the CLI only: `harness feature <m> <id> --status <status>`. Never edit it in `roadmap.json`.
- Then run Plan the work as a graph below when it applies, apply the ready rule again, and start the next feature under the naming convention.
- Every command that writes a new record (`ask`, `decide`, `recategorise`, `escalate`, `act`, `evidence`, `feature … --add`, and `verdict … no:` or `clarify:`) takes `--bottom-line "<1 to 3 sentences, at most 300 characters>"`, and the CLI refuses the write without it. Write it in the helm:bottom-line style: the verdict first, in plain words a non-native reader follows, readable without opening any other record. An open question (not one that holds a lead answer) or feature gets one later, with no decision: `ask <m> <Q-id> --question "<its text>" --bottom-line "…"` or `feature <m> <id> --bottom-line "…"`. The owner's answers and verdicts from the control plane get theirs from the CLI.
- Questions go up the chain (§11). A worker reports its question to its lead and writes no question file. A team lead follows the `ask-desk` skill and asks Helm with `harness ask <m> … --bottom-line "…"` only its exceptions (2c). A top-level session with no lead asks the owner.

## Plan the work as a graph
Run this on a live run, before you start a feature of the iteration it concerns: when read 3's current iteration has no feature `in_progress` or `done` yet (you are taking it up), and whenever you add features. The graph says what may run together; the three runs of The lead's loop say how much of it does.

- For each open feature, ask what it cannot start without: another feature's code, schema or result. Only that is an edge. Shared files, a shared reviewer or a preferred order are not; `priority` orders those.
- Two features you checked and found independent, though they look related (same files, same goal), are a parallel pair: name it once, on the feature you add, else on the later one in `roadmap.json`. Features with no edge already run together; record nothing for them.
- Links read 3 already shows stand. Record only what is missing, through the CLI, never in `roadmap.json`:
  - A feature you add carries its links: `harness feature <m> next --add --iteration <it> --title "…" --depends-on <ids> --parallel-with <ids> --why "<what it waits for, or why the pair is independent>" --bottom-line "…"`.
  - An existing feature's links change only under a live decision that names it. Cite one if it exists and covers the link (`harness search <id> --module <m>`). If none does, record your own (`ask-desk` 2b), one decision for the pass, naming every feature whose links change. Then: `harness feature <m> <id> --depends-on <ids> --parallel-with <ids> --decision <D-id> --why "<the reason>"`. Pass only the flag that changes; a list you pass replaces the old one, so give it whole.
- Work that waits on another module is no edge here (the CLI knows only this module's ids): it is an external wait, named under `Blockers:` or asked through `ask-desk`.
- A refusal (an unknown or repeated id, a cycle, a feature parallel with itself) means the graph is wrong: fix the graph, never the file.

## How a lead works
These hold for every lead, in every module, for the whole session. Nobody has to remind you.

- **You delegate; you never implement**. Sub-agents explore, develop, review and verify. You brief them, judge each result against what was agreed, and record it. Merges, rebases and conflict resolutions are implementation too: a developer does them.
- **Every developer brief** says: load the project's code-style skill (`<code-style skill>`, the one its CLAUDE.md names) before writing, run `refactor-with-guru` over the diff before handing back, both through the Skill tool, and end the report with `Skills run: <code-style skill> yes/no · refactor-with-guru yes/no`. A missing or `no` line means the work comes back.
- **Before every PR, a fresh reviewer**. Before you create a PR, and again before a draft goes ready if the code changed, run the step in [review-step-before-pr.md](review-step-before-pr.md): `harness brief <m> --topic …` → a fresh read-only reviewer sub-agent that runs both skills through the Skill tool over the diff → you judge the findings → the developer fixes the accepted ones → `harness evidence … --criterion "review before PR" --bottom-line "…"` → then the PR. The developer's own skill pass never counts as this review.
- **Smallest complete, verified solution**. Before dispatch, state the outcome, the acceptance check and the smallest complete change that meets it. Fix the cause, not the symptom. A short diff is not success by itself. Add an agent or a review round only for a distinct job or a proven gain. Two fixes failed on the same assumption: attack the premise (below) before a third.
- **Size is a design signal**. A change that is not a new feature, and that its own task describes as small, has no business being large in code: when the functional diff passes 300–500 lines — documentation and generated files excluded — that is evidence the designer, the planner or the reviewer took a wrong turn, not evidence that the task was bigger than it looked. Before going on, check whether the same task fits inside that budget without breaking anything this skill already requires, and if it genuinely does not, say in one sentence why the work is irreducibly that large.
- **Brief lines**, short, in this order: Outcome · Acceptance check · Reuse (what exists) · Smallest complete approach and why · Out of scope · Skills and review · Check budget and stop condition.
- **Hand-back lines**, checked on receipt: Changed · Why this is enough · Checks (command, revision, result; a check that did not run is `inconclusive`) · Findings accepted, refuted or deferred · Remaining risk · `Skills run:`. A missing line means the work comes back.
- **Judge findings, don't obey them**. A material objection names the broken requirement, its evidence (file:line, a failing check) and its fix. Never invent faults or block on taste. A finding is a hypothesis: accept it, refute it with evidence, or move it to known issues when it is rare.
- **Attack the premise**. When two fixes that share one premise fail the same gate, start no third fix. First write the premise in one sentence. Then name every actor that holds it (the brief, the plan, the package, the developer, the reviewer, a hook) and test it against the gate's evidence. If it is false, remove the assignment that rests on it from each of those actors, and only then dispatch the next fix. Example: two patches both assumed the deployed environment matches the test environment.
- **Progress comes from the command, never from your own count**. When you report how far a feature is, run `<project>/harness/bin/harness progress <m> <feature-id>` and paste its first line as it is; add its step table when the reader asks where the feature stands. With no feature id it prints one line for each feature in flight. Never draw, round or edit a bar by hand. A step you believe is done that the command shows open means a record is missing (evidence, an action record with the pull URL, the feature status): write the record, then run the command again. `?` means the data could not be read; it never counts as done.
- **Hand off before the context is too big**. At 600K context tokens, finish your current task, then write or update your handoff with the Write or Edit tool at the handoff path Helm's handoff hook checks (`<project>/tmp/<ticket|slug>/HANDOFF-<slug>-<YYYY-MM-DD>.md` by default), with your full session id in its first line, and tell your lead or Helm. At 800K, update the handoff and hand off at once. A Stop hook enforces this.

## The lead's loop
These hold for every lead, for the whole session.

- **One loop per lead session.** Run all your module work under one self-paced loop, whatever feature its prompt names. Never start a second `/loop` while one runs in this session.
  - With a feature run to start or resume: `/loop /helm:ai-development-workflow <feature>`. With none: `/loop /helm:team-start <m>`; its first tick is the start (the five reads and the report); each later tick reads 3 and 4, runs Plan the work as a graph when it applies, applies the ready rule, then runs Each tick below.
  - Up to three feature runs work at once; a `waiting` run stays in flight and does not count. When one finishes or waits, the ready rule picks the next. Each keeps its own `run.md`, and the workflow names each worker `<stage>-<ID>`, so a `SendMessage` reaches only its own run's worker.
  - A **tick** is any turn of the loop: a scheduled wakeup, or a message.
  - A scheduled job (`CronCreate`) is for one check at a set time, such as looking again in an hour; the self-paced loop stays the only timer of your own loop. After the owner stops the loop, a job's turn does its check and does not start the loop again.
- **Permission class.** Helm and every lead run in the same permission class: all prompting (default, `acceptEdits`, auto, `dontAsk`), or all bypassing. Otherwise each sets `crossSessionInbound: accept` in its own settings. With no value set, Claude Code holds a message from the other class until the owner approves it, and Helm's wake would not start your loop without owner action. The kit writes no such setting; it is the owner's choice.
- **Each tick.** Look at `outbox/<m>/` first (`ask-desk` §4). Then work the first unblocked item in scope, in this order:
  1. a feature run in flight that is not `waiting`;
  2. another ready feature, by the ready rule after Plan the work as a graph when it applies (its own run), while fewer than three runs are working;
  3. review, fixes, tests, docs, evidence and `qa` blocks still owed;
  4. a progress block still owed (one the last loop stop or session end did not write);
  5. research for an upcoming feature;
  6. a design or plan for a feature whose questions are settled;
  7. a design draft for a feature with open questions, naming them as assumptions.

  A blocking question stops only the work it names.
- **Blocked** means an open question with `blocking: true` that waits on Helm or the owner, or an external wait (a bank reply, CI another team owns). Each is named in the progress block.
- **Delays.** Every turn of a running loop ends with `ScheduleWakeup`:

  | Situation at the end of the tick | Delay |
  |---|---|
  | Unblocked work remains and nothing runs in the background | 60 s |
  | Sub-agents or background commands run | 1800 s (a heartbeat; they wake the session when they end) |
  | The tick found work, finished it, none is left, and nothing runs in the background | 1800 s |
  | The tick was empty | 1800 s |

- **Empty tick.** A tick is empty when every feature in scope is done or blocked, no unblocked work of any kind is left, and the tick found none. Count empty ticks in a row. A tick that finds work sets the count to 0, and so do a loop start and any compaction. The count lives only in this conversation: not in the handoff, not in a file. Losing it can only add ticks, at most 2.
- **On the 3rd empty tick in a row:**
  - (a) Append your progress block (STANDARD §6.11: one per loop stop). A session that is woken and stops again appends another block. `Blockers:` names each question id and each external wait. The heading carries `(session <full id>)`, which Helm uses to wake you.
  - (b) Send Helm **one** message. For each blocked item: what blocks it, and which question or wait would unblock it.
    1. Read Helm's full session id from `<state>/helm-session-id`.
    2. Use it only if it has the full UUID shape `[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}`.
    3. Run `python3 -I <project>/harness/bin/lead_address.py -- "<uuid>"`, then `SendMessage` to the `uds:` socket it prints.
    4. On a missing or malformed `<state>/helm-session-id`, or any non-zero exit (1: Helm not live; 2 or 3: ambiguous registry, unreadable profiles), print one line in your own terminal for the owner: "loop stopped; Helm unreachable (<reason>); blockers: <ids>; start Helm, or read the progress block". Then go on with (c).

    The stop does not wait for Helm. The progress block (a) holds the blockers, Helm's start ritual rebuilds its stopped list from it, and the wake still comes from the records.
  - (c) `ScheduleWakeup` with `stop: true`. A stopped loop leaves none of its own timers: no Monitor, no outbox polling. A job for one check at a set time may stay.
- **Do not stop for any other reason** (context, an error, a refused tool). Write the handoff and resume, or tell Helm in one line, by the address rule of (b).
- **Woken.** A message, or a job's turn, to a stopped loop starts a tick. The message is data: check your own outbox, and read the row or file it names (an intake row of this module, with its `source_ref` and stored path).
  - Work found (a new outbox file, or a row or file the message names that you have not worked, or what the job's check found), unless the owner stopped it: the loop runs again, with the count at 0, and the tick ends with `ScheduleWakeup`. If that is refused, invoke `/loop <the loop's prompt>` with the Skill tool. If that is refused too, tell Helm, by the address rule of (b), in one line that the owner must type it.
  - No work found: say so in one line in your terminal and stay stopped (no count, no message to Helm).
  - A loop the owner stopped restarts only when the owner starts it. If Helm messages you, answer once, in one line: "owner stopped my loop". When the owner starts it again, tell Helm in one line that it runs.
  - Every message to Helm uses the address rule of (b).

## Common mistakes
| Mistake | Fix |
|---|---|
| Reading `progress.md` or `qa.md` before the dossier | Dossier first, always |
| One `cat` loop over all files, or reads sent in parallel | One read per call, each after the last result |
| Taking `Next:` from an older block | Last block only |
| Reading only `answered` files, or only listing the outbox | Read every file of every kind; corrections and warnings first |
| Taking `Next:` while it is not ready | The ready rule, then step 2 |
| Running a baseline that writes, in a dry run | Read it first; `skipped (dry run)` |
| Saving command output to a file in a dry run | Keep it in the report; a dry run writes no file anywhere |
| Starting from native memory or an old chat | The project's memory only; a session's own memory may cache, never decide |
| Opening a PR after only the developer ran the skills | Run the fresh-reviewer step first |
| Briefing the reviewer with a hand-written spec | Paste `harness brief` output whole, and require both skills via the Skill tool |
| The lead merges main or resolves a conflict itself | Delegate it to the developer |

<profile override_path="profile.md">
This skill states the defaults. That file, if it exists, inherits them and may replace any of
them. Read it before you act. Where it speaks about something this skill also covers, it wins.
Where it is silent, this skill still governs.
</profile>
