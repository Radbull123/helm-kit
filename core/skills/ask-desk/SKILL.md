---
name: ask-desk
description: Use when a team lead on a module in the project's memory needs an answer it cannot settle from its own work - "ask Helm", "this needs a decision", "who decides X", "is X already decided", "can I go on with Y", "raise a question", "we are blocked on Z" - and when an answered or corrected outbox file arrives for the module. Researches how close questions were settled and what trusted sources say, then decides by default and records the choice; asks only facts still missing after research, a checklist or another change of what the owner agreed, a choice that touches another lead, security, money, irreversible data, or an authorization through `harness ask` with the STANDARD §6.2 fields, marks the feature blocked and moves on; files the qa.md block when the answer comes. Not for a sub-agent (it reports to its lead) and not for answering a question as Helm (harness-log).
---

# Ask desk

**You decide.** Research first: how close questions, escalations and research were settled, and what trusted sources say (context7, official docs, the sources earlier research relied on). Pick what improves the project, record the choice and what it rests on so Helm and the owner can see and undo it, and go on. When the facts are still missing after research, do not guess: ask Helm. Bring Helm only facts still missing after research, a checklist or another change of what the owner agreed, a choice that touches another lead, security, money, irreversible data, or an authorization, with your research and your recommendation.

Deciding is the lead's normal path; a question to Helm is the exception (STANDARD §11 still holds: an active decision that fits is cited, not asked again). This skill is the lead's path from "I need an answer" to "I am working again". The session start is `team-start`; the commands and their limits are in `harness-log`. This skill does not repeat them.

**Who:** the team lead only. A sub-agent reports its question, with its recommendation, to its lead and writes no question file.

## Inputs
- `<m>`: the module. `<root>`: the memory root, default the project's memory folder (`harness status` prints its name). For any other root, put `HARNESS_MEMORY_ROOT=<root>` in front of every `harness` command; without it the CLI writes to the live memory.
- The question in one sentence, and the feature it holds up.

## 1. Find what is like it
Look for questions like yours, not only the same one. Run `harness search <nouns> --any`: it lists the decisions, `qa.md` blocks and questions of every module that hold at least half the nouns (the value, the table, the rule, the feature id), closest first. Then search each noun alone with `--active`, read the escalations the owner answered, and run `harness search --process <nouns>`, which finds how it was done before in progress blocks, evidence records and handoffs. When a fact is missing, look it up (context7, the official docs, the sources earlier research used) and record it with `harness learn` before you go on.

These three are where a fitting decision lives; read them in this order.

| # | Read (under `<root>`) | Take from it |
|---|---|---|
| 1 | `principles.md` | A principle that settles it. The file is absent until Phase 4; then write `principles.md: absent (Phase 4)` under Already checked |
| 2 | `harness search <nouns> --any`, then each noun alone with `--active` | Candidate decisions of every module, `global` ones included. Never read `decisions/INDEX.md` whole. Only an `active` decision can fit. Open each candidate's `decisions/<id>.md` for its full text, confirm its `status` and read its **Decision** section. Follow a `superseded` decision's `superseded_by` to the newest decision and judge that one. A `revoked` decision has no successor and does not fit |
| 3 | `modules/<m>/qa.md` | Earlier answers to the same or a close question. Each block names its decision; check that decision as in read 2 |

Every command that writes a new record (`ask`, `decide`, `recategorise`, `escalate`, `act`, `evidence`, `feature … --add`, and `verdict … no:` or `clarify:`) takes `--bottom-line "<1 to 3 sentences, at most 300 characters>"`, and the CLI refuses the write without it. Write it in the helm:bottom-line style: the verdict first, in plain words a non-native reader follows, readable without opening any other record. An open question (not one that holds a lead answer) or feature gets one later, with no decision: `ask <m> <Q-id> --question "<its text>" --bottom-line "…"` or `feature <m> <id> --bottom-line "…"`. The owner's answers and verdicts from the control plane get theirs from the CLI.

Also list `inbox/helm/` and `inbox/helm/processing/`. If an open question of the module already asks the same thing, do not ask again. Add your new facts with `harness ask <m> <Q-id> --question "<its exact text>" --reword --context "…" [--checked …] [--bottom-line "…"]`, or wait on it (step 3).

Also list `outbox/<m>/`. An `answered` or `corrected` file with no `## <key> ·` block in `qa.md` is unfiled: read it and run `harness qa <m> <Q-id or old D-id>` before you judge any fit; then judge the decision it names.

**A decision fits** when all three hold:
- it is `active`;
- its scope covers the question: the same module, a `cross-module` decision that names the module, or a `global` one;
- its **Decision** text answers this question, and nothing in your case could change that answer (STANDARD §8, `no_material_difference`).

A `pending-review` decision is context, never the fit (STANDARD §7). One exception: when `qa.md` shows that this same question was already answered by a `pending-review` D-CTO, the answer stands inside the module (§10). Cite it as `Answered by D-CTO-… (pending-review, Q-…)` and do not ask a new question. If your case differs materially, reopen that question instead: `harness ask <m> <Q-id> --question "<its exact text>" --reopen [--bottom-line "…"]`.

## 2. Decide, unless it is an exception
Is it one of these: facts still missing after research, a checklist or another change of what the owner agreed, a choice that touches another lead, security, money, irreversible data, or an authorization? Yes: ask Helm (2c). No: an active decision that fits is cited (2a); otherwise you decide (2b).

## 2a. A decision fits: cite it, do not ask
- Write the citation where the question came up: your report, the plan, the PR text. Form: `Answered by D-…: <its Decision section in one line, from decisions/<id>.md>`.
- Run no `harness ask`. Write no question file.
- If two active decisions disagree, that is a question (go to 2c) and both go under Already checked.

## 2b. Decide
Record the choice with `harness decide <m> --decided-by "<session> (lead)" --category <c> --title "…" --statement "<the choice>" --rationale "<what it rests on: D-…, Q-…, sources>" --why "…" --bottom-line "…"`, and cite its id where the question came up, so Helm and the owner can see and undo it. Run no `harness ask`.

The owner decided it in this chat? That is their decision, not yours: harness-log's row "The owner decides something in your chat" says how to record it and what goes to Helm.

## 2c. An exception: ask Helm
Ask through the CLI, never by writing a file. One question per call. Each STANDARD §6.2 field and body section has one flag:

| §6.2 | Flag |
|---|---|
| `module` (and `from`, set by the CLI) | the `<m>` argument |
| `to` | `--to architecture` (default) or `--to product` |
| `category`, `scope`, `tags` | `--category <c>` (required), `--scope module\|cross-module\|global`, `--tags a,b` |
| `kind` | `--kind decision` (default), `info`, or `authorization` (permission for an external action or a live cutover) |
| `priority` | `--priority P0..P3` (required) |
| `blocking`, `feature` | `--blocks <feature or iteration>` when the work cannot go on without the answer (sets `blocking: true`); else `--feature <id>` |
| Title | `--title "<short title>"` |
| **Context** | `--context "<3–5 sentences: what you are building, what you found, why it matters>"` |
| **Question** | `--question "<one specific question>"` |
| **Options the team sees** | `--option "A. … Pro: … Con: …"` and `--option "B. …"`: repeat the flag, at least two |
| **What the team would do** | `--recommendation "<the pick and why>"` |
| **Already checked** | `--checked "<id or file: what it says>"`: one per record you read in step 1, with superseded ones and `principles.md: absent (Phase 4)` |

Add `--bottom-line "…"`, `--why "<1–2 sentences>"` and `--source "<session, feature, date>"`, and set `HARNESS_JOB`. A question that only the owner settles gets its marker when you ask: see the harness-log rows "A question on a subject the owner settles" and "A question's wording or state changes".

For new items on a checklist: pass them with the question, as `--feature <id> --propose="<text>"`, one flag per item, one line of text and no id, since the CLI gives it one and prints it. Such a question asks about those items only, because the last Approve or Reject closes it. For a rewording or a removal: ask a question of its own, name the feature, give each item as `AC-<id>: <text>`, say which are reworded and which removed, and name the owner's decision that agreed the feature. Ask either as P0 or P1: no default settles a proposed item, and the default that a P2 or P3 question gets changes no checklist. An item already decided needs no question: `feature <m> <id> --acceptance … --decision <D-id>`.

The CLI prints `Q-<m>-nnnn`. Check that `inbox/helm/Q-<m>-nnnn.md` exists before you go on.

## 3. While you wait
- Do not wait in a loop and do not poll (STANDARD §11). The one wait allowed is the empty-tick count of `team-start`'s "The lead's loop": at most 3 ticks with nothing to do, then a full stop.
- A blocking question stops only the work it names. Your loop goes on with the next unblocked item. A blocked feature counts toward an empty tick only as `team-start`'s "The lead's loop" defines it.
- If the question blocks the feature you are on, run `harness feature <m> <id> --status blocked`.
- Keep the question id for the next progress block, which you write at session end, or when your loop stops on its empty ticks (harness-log "Session ends"): `Questions: asked Q-…` and `Blockers: Q-…`. The question file already blocks the feature (team-start ready rule), so nothing is lost if the session stops first.
- Take another feature by team-start's rule ("Pick the next feature").
- Before each new task, look at `outbox/<m>/` for the answer.

## 4. When the answer comes
An outbox file arrives as `outbox/<m>/<Q-id>.answered.md` or `outbox/<m>/<old-D-id>.corrected.md`. Team-start read 4 shows it.

| File | Do |
|---|---|
| `<Q-id>.answered.md` | Read it, and how it was reached with `harness thread show <Q-id>`. Run `harness qa <m> <Q-id>`. Work to the decision it names. Set a feature you marked `blocked` back with `harness feature <m> <id> --status in_progress` when you resume it. Note `Questions: answered Q-…` for the next progress block (session end or loop stop) |
| `<old-D-id>.corrected.md` | Read it. Run `harness qa <m> <old-D-id>`. The correction wins over the old decision, even where `decision_refs` still lists the old one |
| `<Q-id>.escalated.md`, `.forwarded.md` | Still open. Keep it in `Blockers:` and keep working on other features |
| A `partial` question back in `inbox/helm/` | Not settled (§10). Keep it in `Blockers:` |

The `qa.md` block is always written by the CLI, never by hand (STANDARD §6.4). An `answered` or `corrected` file is new when `qa.md` has no `## <key> ·` block for it.

When you discussed your question with the owner yourself, add their words and the outcome: `harness thread add <Q-id> --kind result --text "…"`, and send Helm the transcript path and the line. The decision is still Helm's record, not that line.

## Common mistakes
| Mistake | Fix |
|---|---|
| Asking before searching the decisions and `qa.md` | Step 1 first, every time |
| Searching only for the same words | `harness search <nouns> --any`, then each noun alone |
| Asking Helm what is not one of the exceptions | Decide (2b) and record it with `harness decide` |
| Asking because a fact is missing | Research it (step 1), then decide (2b); ask Helm (2c) only when it is still missing, and say where you looked |
| Citing a superseded or revoked decision because the search found it | Open the file; follow `superseded_by`; cite only `active` |
| Treating a `pending-review` D-CTO as the fit for a new question | Cite it as context; ask (§7) |
| Asking the same question twice | Look at `inbox/helm/` first; reword or reopen the open one |
| Judging fits while an outbox answer is unfiled | `harness qa` on it first |
| Writing `inbox/helm/Q-….md` or a `qa.md` block by hand | `harness ask`, `harness qa` |
| Empty Already checked | One `--checked` per record you read, including "absent" |
| Writing a progress block in the middle of the session | Keep the id; write the block at session end or at a loop stop, never between |
| Waiting for the answer in a loop | Mark the feature blocked, then take another |
| Running `harness` against a dry-run root without `HARNESS_MEMORY_ROOT` | It writes to the live memory; set the variable |
