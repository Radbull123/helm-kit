---
name: meeting-intake
description: Turn one meeting dump folder (the transcript and notes the project's meeting fetcher saves) into memory records — knowledge, decisions in the speaker's words, questions, features — with a routing table saved in the dump folder. Classifies every finding by type, timestamp and speaker, applies the meeting authority rule (the product deciders the project names decide product priority and scope; with none named, and for technical, security-zone and the owner's-own-time items, the owner decides), dedupes against existing decisions, questions, K-claims and legacy ids before every write, and writes only through the harness CLI. Use after each meeting dump, or when someone says "intake this meeting", "triage the call into memory", "record what was decided in the meeting", "/meeting-intake <dump folder>". Not for a quick question about a meeting (read the transcript), for pulling the meeting from the meeting tool (the project's fetcher), or for batch triage of many meetings (Phase 3).
---

# Meeting intake

One run takes one dump folder and ends with a validated routing table in that folder and every non-duplicate finding recorded (or handed to the lead). The transcript is the source of truth. This skill reads the dump folder the project's meeting fetcher writes: `transcript.md` with timestamps and speaker labels, plus `agenda.md`, summaries and screenshot captions when the tool has them.

> *Profile section **Tools** names the fetcher and its folder name.*

The meeting tool's and Claude's summaries are only an index: they mis-attribute decisions and mix in later chat.

`MI=<project>/harness/core/skills/meeting-intake/scripts/meeting_intake.py` · `H=<project>/harness/bin/harness` · `MEM=${HARNESS_MEMORY_ROOT:-<memory>}` · `DUMP=<the dump folder>`, for example `tmp/meeting-<date>-<slug>` (workspace-relative, as it appears in `--source`). Run every command from `<project>`, so `$DUMP` resolves. `<project>` is the project root, the folder that holds `harness/` and `.harness/`; `<memory>` is its memory folder, `<project>/<name>` (`harness status` prints the name); `<state>` is its state folder: `state_dir` in `<project>/.harness/project.json`, else `<project>/.harness/state`.

## When it runs

- After each meeting dump, once per dump. Several dumps: one writer, oldest meeting first. Before writing an earlier meeting, read the later meetings' action lists and mark the earlier actions they overtake (`subtype: superseded`, `dup_of` the later record once written).
- On a memory clone (`HARNESS_MEMORY_ROOT=<clone>`) for a dry run or an evaluation. Never run twice on the same dump in live memory: dedupe would flag everything, but a re-run wastes the reader's time.

## Who writes what (STANDARD §3, §11)

| Row | Lead (the module's lead session, or Helm) | Sub-agent dispatched by a lead |
|---|---|---|
| `knowledge` → `learn` | writes | writes (inside the lead's module) |
| `decision`, `change` → `decide` | **does not write** unless the runner is Helm: a module lead lists the row for Helm | **does not write**: lists the row for the lead, who lists it for Helm |
| `decision-needed`, `question` → `ask` | writes | **does not write**: lists the row for the lead |
| `action` → new feature in `roadmap.json` | writes: `$H feature <m> next --add --iteration <current> --title "…" --why "…" --bottom-line "<the verdict first, 1-3 sentences>"` | lists the row for the lead |
| `new-scope`, debt and investment facts | keeps the row (`pending (lead)`) and decides where it goes; writes no file | lists the row for the lead as a question |

A row for another module than the lead's (for example a row about module `search` in a `billing` run) is listed for the lead, not written, unless the runner is Helm.

**`decide` rows are Helm's.** Only Helm's session runs `decide`, and Helm records a meeting row only after its ritual check: `validate`, then the words fetched from the meeting source at that time and speaker. A module lead never records one, and never retries a `decide` that the role guard refused. The lead lists each decide row for Helm with the words, the speaker and `$DUMP#<hh:mm:ss>`, and sets its `record`: `held (Helm records)` for a product decider's row (the form `validate` and `held` accept), `pending (Helm)` for any other.

Questions go up the chain: a sub-agent sends them to its lead, never to the owner. Only the lead asks, and the owner sees questions only through the lead. Never message the owner or anyone else from this skill.

## Steps

1. **Set up.** `export HARNESS_JOB=intake-<date>-<slug>`. Run `python3 $MI dp-status --harness $H` once: `held` or `live` decides how the product deciders' decisions are recorded in this run (section "Held rows"). Write down `git -C $MEM rev-parse HEAD` (the memory SHA) and, if the meeting makes code claims, one pinned `origin/main` SHA of the repository for every code check in this run.
2. **Read the dump.** `transcript.md` in full, in parts if it is long. Then `agenda.md`, the summaries and the screenshot captions, only to find what to re-read in the transcript. Read 2–3 lines around every quote before you attribute it: speech-to-text splits turns mid-sentence and mislabels speakers.
3. **Extract findings.** One finding per distinct fact, decision, question, action or scope item. Each carries `times` (one or more `hh:mm:ss` or `hh:mm:ss-hh:mm:ss`), `speaker` (as labelled, corrected only from context you can quote), `quote` (the speaker's words, at most about 25 words), `finding` (one sentence), `type` and `route`. A sentence that holds a fact and a choice becomes two linked findings. Mark a number or name heard only in speech `speech-to-text` in `finding`.
4. **Classify** with the route table and the authority rules below. Set `group` on every decision-like finding by someone other than the owner, and on every row where the owner assents: `product-priority`, `product-scope`, `technical`, `zone`, `owner-time`, `process` or `timeline`.
5. **Dedupe** each finding before it is recorded (section "Dedupe"). A duplicate gets `dup_of` and is not recorded.
6. **Save and validate the routing table** as `$DUMP/intake-routing.json`, then `python3 $MI validate --memory $MEM $DUMP/intake-routing.json` → must print `0 problem(s)`. Fix every problem before any write.
7. **Record** the non-duplicate rows your role may write (section "Record"). Put each new id in the row's `record`. Re-run the dedupe search for the row right before its write: another writer may have landed it meanwhile.
8. **Close.** Re-run `validate`, then `python3 $MI render --out $DUMP/intake-routing.md $DUMP/intake-routing.json`. `$H doctor` must report 0 problems. Report to the lead: counts by type and route, the ids written, the rows the lead must record, the decide rows listed for Helm, conflicts, and questions.

## Route table by type

| Type | What it is | Route | Command |
|---|---|---|---|
| `knowledge` | A durable fact: domain, customer, code, plan state | `learn` | `learn <m> --topic <file>` |
| `decision` | A choice by someone with authority for it (next section) | `decide` | `decide <m> … --bottom-line "<the verdict first, 1-3 sentences>"` in the decider's words |
| `decision-needed` | A choice someone must make: a statement by a person without that authority, a zone item, a conflict, the owner's assent in their own group | `ask` (lead) / `lead` (sub-agent) | `ask <m> … --bottom-line "<the verdict first, 1-3 sentences>"` |
| `question` | An open question nobody answered in the call | `ask` / `lead` | `ask <m> … --bottom-line "<the verdict first, 1-3 sentences>"` |
| `change` | Alters a recorded decision, by the same authority | `decide` | `decide <m> … --supersedes <D-id> --bottom-line "<the verdict first, 1-3 sentences>"` |
| `action` | Someone will do something | `feature` | New feature in the module's current iteration (lead): `$H feature <m> next --add --iteration <current> --title "…" --why "…" --bottom-line "<the verdict first, 1-3 sentences>"`; title starts with the owner; no `--legacy-ids` |
| `new-scope` | Work with no module or feature to hold it; debt and investment facts | `lead` | Not recorded: `record: pending (lead)`, listed as a question for the lead. Debt and investment facts go to the lead too. Never create a holding list or any `ext/` file from this skill |
| `noise` | Small talk, opinions, context with no durable fact, personal content | `none` | Not recorded; `reason` says why |

Sub-types refine a row without changing its type: `assent`, `conflict`, `relayed`, `proposal`, `claim-vs-code` (a meeting claim checked at the pinned SHA; record the code fact, name the claim, no question), `threat` (an attack path: a question only when it finds a gap in recorded decisions; always `zone:security`), `superseded` (overtaken by a later record, from a meeting or a chat), `personal` (health, family, feelings, remarks about a person: `noise`, no quote kept).

> *Profile section **Subtypes** adds to this list, for the project's own meeting habits. It cannot remove one.*

## Statements by people other than the owner

The **product deciders** are the people the project names in `product_deciders` in `<project>/.harness/project.json` (`human:<name>` ids, none by default); `validate` reads them, and the owner, from there. With none named, the owner decides product priority and scope too, so a product item anyone else raises is a question for the owner.

| Who and what | Type | Record |
|---|---|---|
| **The owner**, in their own words, firmly: they pick an option, state a choice unprompted, or propose it and the call settles on it | `decision` | `decide --decided-by human:owner` |
| **The owner**, tentatively ("we can", "maybe", "I think") and not settled in the call | `decision-needed` (route `lead`) if it needs settling; a fact it contains is `knowledge` | Not recorded as their decision |
| **A product decider** deciding **product priority** (`group: product-priority`) or **product scope** (`group: product-scope`) | `decision` | `decide --decided-by human:<their name> --category priority` / `product` → a `D-P-nnnn`, or held while the D-P interface is missing (section "Held rows") |
| **Anyone else** settling product priority or scope, every one when the project names no product decider | `decision-needed` | A question for the owner (through the lead); quote their words as the recommendation |
| A product decider on a **technical** item (`group: technical`), a **security or irreversible-data** item (`group: zone`, tag `zone:security` / `zone:irreversible-data`), or **the owner's own time or capacity** (`group: owner-time`) | `decision-needed` | A question for the owner (through the lead); quote their words as the recommendation. Zone items never default |
| **The owner's assent** ("okay", "yeah", "right") after another person's proposal | the proposer's | If the item is product priority or scope and the proposer is a product decider: the proposer's `decision`, `subtype: assent`, with the owner's words quoted in `--rationale` (a hedged assent is quoted in full). If it is the owner's group (technical, zone, their time): `decision-needed` with "the owner assented in the meeting: '<words>'" in the context. If the proposer has no authority (anyone but a product decider): `decision-needed` (route `lead`), with the owner's words quoted. **Never** `human:owner` |
| A **conflict between product deciders** | `decision-needed`, `subtype: conflict` | A question for the owner with both positions |
| A product decider against an **active owner decision** | `decision-needed`, `subtype: conflict` | A conflict question for the owner; their decision holds until they answer |
| A product decider's **process** rule, or a **timeline** statement | process: `decision-needed` (lead); timeline: `knowledge` | Never a decision through this skill: the D-P interface takes only `product` and `priority`. A rule that repeats an owner decision is `dup_of` that decision |
| **Anyone else** (other team members, customers, outside staff) | facts: `knowledge`; directives and proposals: `noise` | A fact is recorded as heard ("<name> said …"). A directive or proposal reaches memory only when the owner relays it (`subtype: relayed`, then it is the owner's decision with the relay as source) |
| A **proposal** nobody settled in the call | `decision-needed` (route `lead`) if someone must settle it; else `noise` | Not recorded as a decision |

`validate` refuses: an owner decision where the owner does not speak or the row is `assent`; a product decider's decision outside `product-priority`/`product-scope`, with a category other than `product`/`priority`, or with a `record` that is not `D-P-nnnn` or `held (…)`; any decision with a `zone:` tag; a decision by anyone else (by anyone but the owner, when the project names no product decider); a `conflict` recorded as a decision; the route `holding`; a non-noise row without a `quote`. It checks authority on every decision row, recorded or not.

## Dedupe — before every record

1. **Once per run:** `python3 $MI neighbours --memory $MEM --date <YYYY-MM-DD>` lists every record that already cites this meeting; read them all. Do the same for any later meeting already in memory.
2. **Per finding:** run `python3 $MI search --memory $MEM "<quote>"` and again with your own paraphrase and the domain terms: a restatement can share no keyword with the original. Keep numbers, durations and names in the paraphrase ("30 days"): an old claim may hold the same number inside a longer text. Read every hit marked `DUP?` (score ≥ 0.5) and judge by meaning. Resolve any id the dump or a summary names with `python3 $MI lookup --memory $MEM <id>` (it takes new ids, `<task>/<old id>`, `<task> <old id>` and bare `K-nnn`).
3. **Judge:**
   - same content → `dup_of: <id>`, `route: none`, not recorded; `reason` names the id;
   - refines or corrects a claim → `learn … --supersedes <K-id>`;
   - alters a decision, same authority → `change` with `supersedes`;
   - a hit that holds the same number for the same thing ("audit logs are kept 30 days") is a duplicate, whatever its rank or score;
   - overtaken by a later meeting → `subtype: superseded`, `dup_of` the later record;
   - a held legacy record (`<task>/<id>`, `held-decision`) still counts as recorded;
   - a product decider's words already stored only as **knowledge** do not count as their decision: record the D-P and cite the K-id in `--rationale`.
   - Write `dup_of` as `lookup` prints it: `D-…`, `Q-…`, `<PREFIX>-nnn`, `<module>/K-nnn`, or `<task>/<id>`.
4. The search covers decisions, questions (open and archived), K-claims (replaced ones show `replaced by K-…`), roadmap features and their `legacy_ids`, and ledger records the migration held back.

## Record — CLI only

Every write goes through `$H` and carries `--why "<1–2 sentences: why and in what scope>"`, and uses this source form: `--source "$DUMP#<hh:mm:ss>"` (the start of the finding's first range; the full range goes in the claim or context). Never edit a CLI-owned file. If the CLI prints `warning: … not committed`, stop writing and tell the lead: the record is on disk but not in git (on a clone, the clone lacks a git identity; the run's setup must give the clone its own `user.name` and `user.email`, never a person's).

The three `decide` rows below (the owner's decision, a product decider's decision, change) are run by Helm only; a module lead lists them (section "Who writes what").

| Row | Command |
|---|---|
| Knowledge | `$H learn <m> --topic <file.md> --claim "<fact>. <Speaker>: '<quote>' [<range>]" --source "$DUMP#<hh:mm:ss>" --why "…"`. A code fact adds `--observed-rev <pinned sha>`. An unchecked claim or a speech-to-text number starts the claim with `Hypothesis (unchecked):`. An owner habit they state in the call is listed for the lead; their load or health is `noise` |
| The owner's decision | `$H decide <m> --decided-by human:owner --category <c> --statement "<their words>" --source "$DUMP#<hh:mm:ss>" --why "…" --bottom-line "<the verdict first, 1-3 sentences>"`. It carries only reasons they said in the call, quoted in `--rationale`. Never write a guessed reason. If they gave none, leave `--rationale` out and list a motivation question for the lead with your best guess as a suggestion; only what the owner confirms or writes themselves is ever recorded as their motivation. `--why` says why the write is made, never why the owner chose |
| A product decider's decision | `$H decide <m> --decided-by human:<their name> --category priority --statement "<their words>" --source "$DUMP#<hh:mm:ss>" --meeting "$DUMP#<hh:mm:ss>" [--rationale "the owner: '<assent words>'"] --why "…" --bottom-line "<the verdict first, 1-3 sentences>"` → `D-P-nnnn`. Run it **only** when this run's `dp-status` said `live`. When it said `held`, do not run it: record nothing for that row, set `record: held (D-P interface)` and hand it to the lead. Safety nets: if the CLI still refuses (`unrecognized arguments: --meeting`, or the owner refusal), hold the row the same way; if it prints any id that is not `D-P-nnnn`, stop all writes and tell the lead. **Ignore the CLI's hint**: never record it as `human:owner`, nor as the session or the lead |
| Question | `$H ask <m> --priority P0..P3 --category <c> --kind decision --question "…" --context "<speaker>: '<quote>' [<range>]" --recommendation "…" --source "$DUMP#<hh:mm:ss>" [--tags zone:security] [--blocks <feature>] --why "…" --bottom-line "<the verdict first, 1-3 sentences>"`. The CLI assigns the id |
| Change | `$H decide <m> … --supersedes <D-id> --bottom-line "<the verdict first, 1-3 sentences>"` |
| Action | Lead: `$H feature <m> next --add --iteration <current> --title "<Owner>: <action> (<DUMP date> [hh:mm:ss])" --why "…" --bottom-line "<the verdict first, 1-3 sentences>"`. The CLI makes it `pending` (STANDARD §6.10). This command takes no `--source` |
| New scope, debt, investment | Nothing is written: `route: lead`, `record: pending (lead)`, and the row is a question in the report to the lead |

### Held rows (product deciders' decisions before the D-P interface is live)

- A held row stays in `intake-routing.json` with `route: decide` and `record: held (D-P interface)`, and is listed in the report to the lead. `validate` accepts it.
- A row is held because `dp-status` says `held` (the CLI's `decide --help` does not offer `--meeting` together with the D-P prefix), not because a write was refused; the refusal is only a safety net.
- `python3 $MI held --memory $MEM $DUMP/intake-routing.json` lists every held row with its source (`$DUMP#<hh:mm:ss>`), its row key (`intake-row:$DUMP#<hash of speaker, start and quote>`) and `pending`, or `recorded <D-P id>` once a D-P decision has that source **and** carries that row key in its `why`. Two held rows with one row key fail `validate`.
- When D-P is live, Helm re-records each `pending` row with the D-P command above, from the row's own quote, `decided_by`, `category`, source and `--meeting`, and with `--why` naming the routing-table row and its row key (`Back-fill of $DUMP/intake-routing.json <F-id>, <row key>`), so a resumed back-fill skips exactly the rows already written. Dedupe first, as for any write. Re-running `held` afterwards shows `recorded`, so a second pass writes nothing. Then set the row's `record` to the D-P id and re-run `validate`.

**Provenance** (the CLI derives it from the author): The owner's decision heard in the recording is `user-confirmed`; a product decider's decision under the meeting authority rule is `user-confirmed` with `decided_by: human:<name>`; a fact heard in the call is knowledge as heard; an unchecked code claim or a speech-to-text number is a hypothesis; a lead's or agent's answer is `observed`.

## Routing table — `$DUMP/intake-routing.json`

```json
{"dump": "tmp/meeting-2026-01-15-team-sync", "meeting_date": "2026-01-15",
 "memory_sha": "<sha>", "code_sha": "<sha or null>", "cli": "<project>/harness/bin/harness", "runner": "lead | sub-agent",
 "findings": [{"id": "F-01", "times": ["00:02:34-00:02:43"], "speaker": "The owner", "quote": "…", "finding": "…",
   "type": "knowledge", "subtype": null, "group": null, "decided_by": null, "category": null, "tags": [],
   "route": "learn", "module": "search", "topic": "ranking-rules.md",
   "dup_of": null, "supersedes": null, "record": "K-nnn", "reason": null}]}
```

`render` writes `intake-routing.md` beside it. Every finding keeps its row, noise included, so the totals are checkable.

## Done when

- `validate` prints `0 problem(s)` for the final table, and every row has a timestamp and a speaker.
- Every non-duplicate row your role may write has its `record` id, or `held (…)` with the reason; every row for the lead is in your report, and every decide row a module lead found is listed for Helm.
- `$H doctor` reports 0 problems, and `intake-routing.md` is in the dump folder.

<profile override_path="profile.md">
This skill states the defaults. That file, if it exists, inherits them and may replace any of
them, except the meeting authority rule and what `validate` refuses, which come from STANDARD and
no profile overrides. Read it before you act. Where it speaks about something this skill also
covers, it wins. Where it is silent, this skill still governs. If it names a path or a tool that
is missing, say so and use the default rather than guessing.
</profile>
