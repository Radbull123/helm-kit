# ai-development-workflow — protocols

Templates and rules the orchestrator follows verbatim. Placeholders in `<angle brackets>`.

## run.md (checkpoint; write before the first dispatch)

run.md is the run's operational state: stages, rounds, worktree, `BASE_SHA`, the model chosen per dispatch, and pointers to the records. It is never a record itself: decisions, questions, answers and gate verdicts live in Helm, written through `harness`.

```markdown
# ai-development-workflow — <ID>
feature: <ID> · <title>   module: <m>   started: <ISO>   base_sha: <sha>
ticket: none | <ticket the feature's brief names>   worktree: PENDING | <WORKTREE>   branch: PENDING | <BRANCH_PATTERN>   pr: PENDING | #<n>
waiting: none | {stage, worker name, Q-ids, since}

| stage     | status  | rounds | worker name        | reviewer name                                           | result (one line) |
| --------- | ------- | ------ | ------------------ | ------------------------------------------------------- | ----------------- |
| design    | PENDING | 0      | design-<ID>        | design-reviewer-<ID>                                    |                   |
| plan      | PENDING | 0      | plan-<ID>          | plan-reviewer-<ID>                                      |                   |
| implement | PENDING | 0      | impl-t<N>-<ID>     | spec-t<N>-<ID>, quality-t<N>-<ID>, branch-reviewer-<ID> |                   |
| pr        | PENDING | 0      | pr-fixer-r<N>-<ID> | pr-reviewer-<ID>                                        |                   |

## dispatches (one row per Agent call, written before it)
| name | role | model, effort (classifier) | classifier stderr line, or fallback and why | rung up from |
|------|------|----------------------------|---------------------------------------------|--------------|

## implement tasks (filled when plan is DONE)
| task | title | implementer | spec-review | quality-review | commit |
|------|-------|-------------|-------------|----------------|--------|

## answers (citations only; the records are in Helm)
- <stage> · <question> → Answered by D-…: <its Decision section in one line, from decisions/<id>.md> | Q-<m>-nnnn answered in outbox → D-… | accepted worker assumption (<worker>: <assumption>)
```

Statuses: `PENDING | RUNNING | waiting | DONE | FAILED`. Flip a row the moment its state changes. On every loop tick (SKILL.md §7), continue from the first row that is not `DONE`. Paste the answers list into every re-created subagent.

## Worker return schema

```yaml
status: DONE | DONE_WITH_CONCERNS | NEEDS_CONTEXT | BLOCKED
summary: <≤5 lines>
artifacts: [{path, note}]
questions: [{id, question, assumption, confidence: high|medium|low, blocking: true|false}]
concerns: [<one line each>]
verification: [<command → observed result>]
```

Parse `status` first. `questions[]` drive the certainty rule. An Implement task with an empty `verification` is treated as `DONE_WITH_CONCERNS`.

## Reviewer verdict schema

```
Approve. | Request Changes.
<≤5 evidence lines, ≤15 words each>
Findings:
- P0 <defect|uncertainty|preference> <what breaks> — <file:line | failing check | spec §> — <smallest fix>
- P1 …
- P2 … - P3 … - P4 …
Verified: <claim — command / output / source seen>
Assumed: <claim — why it could not be verified>
Lanes:   (PR stage only: the folded lanes table, on the lines below)
| Lane | Quality | Why | Risk | Why |
Score: <verdict> · mean quality <m> · composite risk <c>   (PR stage only)
Gate: <one acceptance item id or the stage gate> — <pass | fail> — <the commit judged>
```

One `Gate:` line per item judged. Severity: `P0` wrong or unsafe (<SENSITIVE_AREAS>, data loss); `P1` misses spec or plan, untested behaviour (a test `helm:test-policy` calls for is missing, or could not fail), required skill's artifacts missing; `P2` should fix; `P3` nit; `P4` taste.

## Advance rule (mechanical)

> ***No profile overrides this section.*** It is the gate; a run that advances on a looser rule advances on a verdict that did not pass.

Advance when all three hold: verdict is `Approve.`; no `P0` or `P1` line; the Ready-check passes.

- `Approve.` with a `P0`/`P1` line, or with a `Gate: … fail` line, is a schema violation: treat as `Request Changes.`, quote the contradiction, re-run the reviewer.
- `Approve.` above `Score: changes needed` is a schema violation: treat as `Request Changes.`, quote the contradiction, re-run the reviewer.
- Missing `Verified:` block or `Gate:` line: re-run the reviewer. A gate without its artifact did not run.
- At the PR stage, the `Score:` line carries no reasons, so the lead cannot judge a missing or off-scale lane from it. The lead re-runs `<LANES_SCRIPT>` (with `--design` decided by the same UI-path match as the reviewer's Step 1) on the verdict's `Lanes:` table; when the script's result or mean differs from the `Score:` line, or the table is missing, re-run the reviewer.
- `Approve.` with open `P2`–`P4`: `SendMessage` the worker "your call; report what you took and what you declined". If it edited the artifact, run one delta review that checks only for new `P0`/`P1`.

## Gate evidence

Every verdict of a stage's gate — `design-reviewer-<ID>`, `plan-reviewer-<ID>`, `branch-reviewer-<ID>`, `pr-reviewer-<ID>`, every round, approve or reject — becomes evidence on the feature before the loop goes on. One record per `Gate:` line:

```sh
harness evidence <m> --feature <ID> --criterion "<item>" --checker "<reviewer name> round <n>" \
  --artifact-rev <sha> --result pass|fail --ref "<artifact path | PR link>" --why "<stage> gate of <ID>" \
  --bottom-line "…"
```

| Reviewer | `--criterion` | `--artifact-rev` |
|---|---|---|
| `design-reviewer-<ID>` | `design gate` | `BASE_SHA`; the spec is uncommitted, so its path goes in `--ref` |
| `plan-reviewer-<ID>` | `plan gate` | `BASE_SHA`; the plan is uncommitted, so its path goes in `--ref` |
| `branch-reviewer-<ID>` | `review before PR` (the fresh review `helm:team-start` requires before a PR) | the worktree's `HEAD` |
| `pr-reviewer-<ID>` | each acceptance item id of the feature, one record per id | the PR's `HEAD_SHA` |

- `BASE_SHA` for a design or plan gate: it is the code the artifact was made against, and a stage gate is not an acceptance item, so it never moves the feature's `artifact_rev`.
- An acceptance item's evidence sets the feature's `artifact_rev` to its sha, and done counts only evidence at that sha. So every round that records acceptance evidence records every item, all at that round's `HEAD_SHA`, never a subset.
- The task reviewers' (`spec-t<N>-<ID>`, `quality-t<N>-<ID>`) `Gate:` lines go in run.md's tasks table, not into Helm.

## Ready-check (orchestrator, before marking a stage DONE)

1. No question of this stage is open: run.md `waiting` is none, and every Q-id the stage raised is answered in the outbox.
2. The stage artifact exists at its overridden path under `<RUN_DIR>`.
3. Leak check is empty: `git -C <REPO_ROOT> status --porcelain -- ':(glob)**/docs/superpowers/**'` and, once the worktree exists, `git -C <WORKTREE> status --porcelain -- ':(glob)**/docs/superpowers/**'`.
4. The reviewer's `Verified:` block is non-empty, and its gate evidence is recorded.
5. For Implement: `git -C <WORKTREE> status --porcelain` is empty — the worktree is committed and clean — and, where the profile's **Project brief** names a gate hook under **Tests**, what that hook requires also holds.

## Certainty rule

> ***No profile overrides this section.*** It is SKILL.md §4, written out for the orchestrator to follow.

An answer is high certainty only when you can cite its source: the feature's brief and acceptance, and the ticket it names with its comments; a doc anchor already in the run's brief; the project's agent instructions (`AGENTS.md`, `CLAUDE.md`); a principle, an `active` decision or a `qa.md` answer found as `helm:ask-desk` §1 searches, or a claim in the module's dossier and domain files; an answer read from the module's outbox. A worker assumption marked `confidence: high` that contradicts none of these is accepted and logged as `accepted worker assumption`. Everything else goes through `helm:ask-desk`: the lead decides and records it as `helm:ask-desk` §2b says, or asks Helm one of the exceptions. A `BLOCKED` with no rung left goes the same way. Write the citation in run.md's answers list before relaying it. If you cannot cite, you do not have it.

## Ask + wait

1. **Settle it from the records first**, as `helm:ask-desk` §1 says: `principles.md`, `decisions/INDEX.md` (a row holds a decision's short title) and each candidate's `decisions/<id>.md`, `modules/<m>/qa.md`, the open questions in `inbox/helm/`, any unfiled answer in `outbox/<m>/`. A fitting `active` decision → write `Answered by D-…: <its Decision section in one line, from decisions/<id>.md>` in run.md's answers list, `SendMessage` the worker, and go on. No `harness ask`.
2. **Nothing fits: decide it** and record it as `helm:ask-desk` §2b says, `SendMessage` the worker, and go on. **One of its exceptions: raise it**, one `harness ask <m> … --bottom-line "…"` per question, with the fields §2c lists: `--blocks <ID>` when the worker cannot go on without it, else `--feature <ID>`; the worker's `assumption` as `--recommendation`; at least two `--option`s; one `--checked` per record read in step 1. A question only the owner settles gets its marker (`helm:harness-log`). Check that `inbox/helm/Q-<m>-nnnn.md` exists.
3. A question that blocks the feature → `harness feature <m> <ID> --status blocked` (ask-desk §3).
4. run.md: stage `waiting`; `waiting: {stage, worker name, Q-ids, since}`.
5. Commit the worktree first — a wait never starts with an uncommitted worktree (or, where the project names a gate hook, one that breaks what it requires) — then print the Q-ids and their questions in the terminal and end this run's part of the tick (SKILL.md §7). No poll, no cron.

**On the next loop tick** (SKILL.md §7), for each Q-id in `waiting`:

- `outbox/<m>/<Q-id>.answered.md` → read it, `harness qa <m> <Q-id>`, add its citation to the answers list.
- `<Q-id>.escalated.md`, `.forwarded.md`, a `partial` question back in `inbox/helm/`, or nothing yet → still open.
- An `<old-D-id>.corrected.md` for a decision the run cited → `harness qa <m> <old-D-id>`; the correction wins, and the worker that relied on the old one hears of it.

Any Q-id still open → say which in the terminal and end this run's part of the tick again. All answered → `harness feature <m> <ID> --status in_progress` if it was blocked; run.md `waiting: none` and the stage `RUNNING`; `SendMessage(to: "<worker name>")` (run.md's worker name, which ends in `-<ID>`) with each answer and a one-line interpretation (a re-created worker gets the answers list pasted); continue the stage loop in SKILL.md §2.
