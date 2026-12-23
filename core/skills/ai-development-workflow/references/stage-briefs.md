# Stage briefs — the prompt bodies the orchestrator pastes

Every dispatch is `Agent(subagent_type: <role>, name: <name>, description: <short>, model: <classifier>, effort: <classifier>, prompt: <brief>)`, with model and effort from the classifier run on this brief (`config.md` § Model and effort) and logged in run.md first. Every brief carries, in this order: the run header, the pasted context, the task, the rules, the return schema reminder. Names are the `SendMessage` address, so they are stable per stage and per run (`design-<ID>`, `plan-<ID>`, `impl-t3-<ID>`, `spec-t3-<ID>`, `quality-t3-<ID>`, `branch-reviewer-<ID>`, `pr-fixer-r2-<ID>`, `pr-reviewer-<ID>`). Every gate verdict — `design-reviewer-<ID>`, `plan-reviewer-<ID>`, `branch-reviewer-<ID>`, `pr-reviewer-<ID>`, each round — is recorded by the orchestrator as evidence on the feature, one record per `Gate:` line, before the loop goes on (`protocols.md` § Gate evidence).

## Run header (every brief)

```
Run: <ID> · stage: <stage> · round: <n>
Feature: <ID> · <title> (module <m>)
BASE_SHA (origin/<default branch>, pinned): <sha>
Artifacts: <RUN_DIR>/  (write only where this brief says)
Worktree: <none yet | <WORKTREE> on <BRANCH_PATTERN>>
Values (from the profile): REPO_ROOT=<REPO_ROOT> · REPO_SLUG=<REPO_SLUG> · RUN_DIR=<RUN_DIR> · WORKTREE=<WORKTREE> · TEST_CMD=<TEST_CMD> · SENSITIVE_AREAS=<SENSITIVE_AREAS>
You cannot reach a human. Your user is the orchestrator: every question goes in your return, never to a person. Return the schema at the end of this brief.
```

## Pasted context (every brief; the orchestrator fills these)

- The feature's title, acceptance items and brief, verbatim (SKILL.md §1 step 2); the ticket the brief names and its comments, if any.
- run.md's answers list, in full.
- `references/project-brief.md` filled from the profile's **Project brief**, verbatim, with the run's doc anchors appended.
- The previous stage's artifact path(s).

---

## Design — worker `design-<ID>` (`helm:designer`)

```
Run superpowers:brainstorming end to end. Do not summarize or skip its steps. The reviewer will check its artifacts.
Substitutions, because your user is the orchestrator:
- batch every question into ONE NEEDS_CONTEXT return, each with `assumption` and `confidence`;
- skip the Visual Companion offer;
- write every design section, then return DONE; the reviewer replaces per-section approval;
- terminal state is DONE — do NOT invoke superpowers:writing-plans.
Spec path: <RUN_DIR>/design/spec.md (overrides the skill's docs/superpowers/specs/ default). Do not commit it.
Read project code only via `git -C <REPO_ROOT> show <BASE_SHA>:<path>`. Never write under <REPO_ROOT>.
Required in the spec: a one-page design card at the top (measurable success criteria tied to acceptance items; failures the system must survive, each with behaviour and test; trust boundary: who may call what, untrusted input, <SENSITIVE_AREAS> touch; plus the chosen approach; and, where the feature has a cost or latency exposure, its budget in numbers), then context explored (paths/anchors), 2–3 approaches with trade-offs and the chosen one, sections for architecture / components / data flow / error handling / testing, diagrams where the design has structure, flow or state (component for structure, sequence per key flow, state per stateful object; mermaid unless the project brief names another notation), and a closing "Decisions applied" list naming each decision (`D-…`) or accepted assumption.
Decide every test the spec names — each failure's test in the card and the testing section — with helm:test-policy: the one-sentence rule it proves and the layer its boundary calls for.
Scope check: if the ask is several independent subsystems, say so in `concerns` and design only the first slice.
```

## Design — reviewer `design-reviewer-<ID>` (`helm:reviewer`)

```
You review <RUN_DIR>/design/spec.md against the feature's acceptance items and brief, and the project brief.
Required skill for the worker: superpowers:brainstorming. Required in the spec: the design card first (all four items; a missing item → P1; a trust boundary that ignores a <SENSITIVE_AREAS> path → P1); then the brainstorming artifacts: context explored, 2–3 approaches with trade-offs, chosen approach with reason, the five design sections, the diagrams the design calls for, "Decisions applied". Any missing → P1.
Then attack: an acceptance item or brief requirement with no home in the spec (P1); a spec statement that contradicts a doc anchor in the brief (P1, or P0 if it touches <SENSITIVE_AREAS>); an untestable requirement (P2); a named test helm:test-policy would not accept — the wrong layer for its boundary, or one it says never to write (P2); a design that needs a schema migration but does not say how it ships, or breaks the migration rule the project brief states, if it states one (P2); scope too big for one PR (P2).
Read-only. Return the verdict schema, its gate line `Gate: design gate — <pass|fail> — <spec path> at <BASE_SHA> (uncommitted)`.
```

---

## Plan — worker `plan-<ID>` (`helm:planner`)

```
Run superpowers:writing-plans end to end. Do not summarize or skip its steps. The reviewer will check its artifacts.
Input: <RUN_DIR>/design/spec.md (pasted below).
Plan path: <RUN_DIR>/plan/plan.md (overrides docs/superpowers/plans/). Do not commit it.
Pre-answered: execution is Subagent-Driven; do not ask "Which approach?".
Every **Files:** path must exist at <BASE_SHA> (`git -C <REPO_ROOT> cat-file -e <BASE_SHA>:<path>`) or be marked Create.
Which tests each task needs, at which layer and how many, is decided with helm:test-policy and its profile; the steps write them in red→green→commit order.
Steps run from the worktree: `cd <WORKTREE> && <TEST_CMD> <path>`. Commit subject in the project brief's format (its Branch, worktree, commits heading), with <FEATURE> = <ID>.
Fold in: what the project brief says runs before a commit and a push, and the local test scope it allows (by default <CHECK_CMD> before a push and no wider test run); the migration rule it states, if any — where it says a schema change ships on its own, and the spec needs one, the plan's first task says so and stops there; whatever the project brief's Tests heading says a change must add in the same PR.
```

## Plan — reviewer `plan-reviewer-<ID>` (`helm:reviewer`)

```
You review <RUN_DIR>/plan/plan.md against the spec and the project brief.
Required skill for the worker: superpowers:writing-plans. Its artifacts: the header block (`# … Implementation Plan`, the `> **For agentic workers:**` line, Goal, Architecture, Tech Stack), a File Structure section, tasks with **Files:**, 2–5-minute checkbox steps in red→green→commit order with full code. Any missing → P1.
Then attack: a placeholder (TBD, TODO, "similar to Task N") → P1; a **Files:** path absent at <BASE_SHA> and not marked Create → P1 (check each with cat-file); a spec requirement with no task → P1; a step that writes code before its failing test → P1; judged with helm:test-policy, a rule a task changes with no test → P1, a test it says never to write or past its budget → P2 (a repeated class or a shared function's repeated table → P1, a protection's only guard excepted); a type or name used inconsistently across tasks → P2; a test run wider than the local scope the project brief's Tests heading allows (by default `<TEST_CMD> <path>` or `<CHECK_CMD>`) → P2; a migration placed against the project brief's migration rule, where it states one → P2.
Read-only. Return the verdict schema, its gate line `Gate: plan gate — <pass|fail> — <plan path> at <BASE_SHA> (uncommitted)`.
```

---

## Implement — worktree (orchestrator, once, after Plan is DONE)

> *Profile section **Worktree setup** replaces the default preparation below (which untracked files to copy from `<REPO_ROOT>`, and the install command). The two `git worktree` lines are not part of it.*

```
git -C <REPO_ROOT> worktree list            # reuse if the branch already has one
git -C <REPO_ROOT> worktree add <WORKTREE> -b <BRANCH_PATTERN> <BASE_SHA>
```
Then prepare the worktree as the profile's **Worktree setup** says. Without one: `cp <REPO_ROOT>/.env <WORKTREE>/.env` when that file exists, then the install command the project brief names, run in `<WORKTREE>`.
Record the path in run.md. Never `EnterWorktree`. Fill the `## implement tasks` table in run.md from the plan, one row per task.

## Implement — worker `impl-t<N>-<ID>` (`helm:developer`, fresh per task)

Dispatch: `Agent(subagent_type: helm:developer, name: "impl-t<N>-<ID>", model, effort)` from the classifier, run on this brief with the task's rules as its `acceptance`; written into run.md's dispatches table first. A `BLOCKED` or `DONE_WITH_CONCERNS` return is re-dispatched one rung up (`config.md`).

```
You are implementing Task <N>: <title>.
## Task (full text from the plan — do not open the plan file)
<pasted task text, including every step and code block>
## Context
<plan header (Goal/Architecture/Tech Stack); one-line results of tasks 1..N-1; files they created>
## Rules
Which tests, at which layer, how many and how named: helm:test-policy. The order is superpowers:test-driven-development, rigid: write the failing test, run `cd <WORKTREE> && <TEST_CMD> <path>` and quote the failure, implement the minimum, run again and quote the pass. Commit with `git -C <WORKTREE> add <files>` and `git -C <WORKTREE> commit -m "<subject>"`, the subject in the project brief's format with <FEATURE> = <ID>. Never push. Never `git add .`. Never EnterWorktree. helm:code-style applies.
If the code and this brief leave something unclear, ask before starting (NEEDS_CONTEXT). Return BLOCKED rather than guess.
## Return
The worker schema. `verification` must contain the red run and the green run, quoted, and the commit sha in `artifacts`.
```

## Implement — reviewer `spec-t<N>-<ID>` (`helm:reviewer`)

```
Spec compliance for Task <N>. The implementer's report is a hypothesis, not evidence.
## What was requested
<pasted task text>
## What the implementer claims
<its return>
## Range
git -C <WORKTREE> diff <commit before task>..<commit after task>
Compare line by line: missing requirements (P1), extra unrequested work (P2), misread requirements (P1), a test that would still pass with the change reverted — helm:test-policy §4 (P1), a `verification` with no failing run quoted (P1).
Read-only. Return the verdict schema.
```

## Implement — reviewer `quality-t<N>-<ID>` (`helm:reviewer`, only after `spec-t<N>-<ID>` approved)

```
Code quality for Task <N>, range git -C <WORKTREE> diff <before>..<after>.
Lenses: helm:code-style (names encode role, named result types, named constants, and the rules of its leaf for the project's language), the helm:refactor-with-guru smell catalog (long method, feature envy, data clumps, duplicated logic, magic numbers), one responsibility per file, the tests judged with helm:test-policy (what never to write, naming), any rule the project brief's Principles heading says every change of a given kind must follow, on every change it covers. Formatter output is never a finding.
Read-only. Return the verdict schema.
```

## Implement — reviewer `branch-reviewer-<ID>` (`helm:reviewer`, after the last task)

```
Whole-branch review: git -C <WORKTREE> diff <BASE_SHA>..HEAD against the plan (pasted) and the spec (pasted).
Every task delivered (P1 if not); nothing uncommitted (`git -C <WORKTREE> status --porcelain` empty, else P1); every test the plan named, and everything the project brief's Tests heading says this change must add, delivered (P1); cross-task consistency (P2); leak check `git -C <WORKTREE> status --porcelain -- ':(glob)**/docs/superpowers/**'` empty (P1).
Read-only. Return the verdict schema, its gate line `Gate: review before PR — <pass|fail> — <full sha of HEAD>`.
```

## Implement — refactor pass `refactor-pass-<ID>` (`helm:developer`, only when the diff adds logic)

```
The branch is green and reviewed. Run the helm:code-style self-check over `git -C <WORKTREE> diff <BASE_SHA>..HEAD`, then a /helm:refactor-with-guru pass: surface smells from the refactoring.guru catalog, apply only behavior-preserving fixes that clearly improve the diff, re-run the affected tests (`<TEST_CMD> <path>`) after each edit and quote the pass, commit with a subject in the project brief's format, saying it is a refactor and what, with <FEATURE> = <ID>. Note the smells you chose not to fix. Write the notes to <RUN_DIR>/plan/refactor-notes.md. Never push.
```

---

## PR — open (orchestrator)

1. `cd <WORKTREE> && <CHECK_CMD>` — quote the result. Red → dispatch `pr-fixer-r0-<ID>` with the output; never fix it yourself.
2. Write `<RUN_DIR>/pr/body.md` in the body shape the project brief gives (else as helm:pr-description writes it). Run `<PR_BODY_LINTER> < <RUN_DIR>/pr/body.md`; fix the draft on any hit.
3. `git -C <WORKTREE> push -u origin <branch>`. This push, the PR's creation and every later push are external actions: wrap each in `harness act <m> --kind github-edit … --status requested --bottom-line "…"` and its outcome (which takes `--bottom-line` too), as `helm:harness-log` says. The PR's creation takes kind `github-pr` instead; its outcome has the PR's URL as the receipt and the feature id in `--why`, or `harness progress` does not find the PR.
4. Open the pull request with the forge's tool (profile **Tools**) or `gh pr create`: repository `<REPO_SLUG>`, base the project's default branch, head `<branch>`, title in the project brief's commit-subject format with <FEATURE> = <ID>, plus the ticket where the project brief's Draft PR heading wants it, body from `<RUN_DIR>/pr/body.md`, draft. With `gh`: `gh pr create --repo <REPO_SLUG> --draft --base <default branch> --head <branch> --title … --body-file <RUN_DIR>/pr/body.md`.
5. Where the project brief's Draft PR heading names a label this change needs, add it.
6. `ToolSearch("subscribe_pr_activity")`; call it if present. Otherwise read `gh pr checks <n>` and `gh api /repos/<REPO_SLUG>/pulls/<n>/comments` at the start of each PR round.
7. Record `pr: #<n>` in run.md.

## PR — reviewer `pr-reviewer-<ID>` (`helm:reviewer`)

`<LANES_SCRIPT>` is `<this skill's folder>/scripts/review_lanes.py`, an absolute path the orchestrator fills in when it builds this brief. It is not a §9 Values row: the path ships with the skill. The orchestrator also pastes Appendix C from the `review-pr-full` command that ships with this skill's release.

```
Review PR #<n> of <REPO_SLUG> as /helm:review-pr-full does. Nested dispatch may work from this role: send Pass A and Pass B below as two `Agent(subagent_type: general-purpose, model: opus)` calls in ONE message so they run concurrently, each owning its half of the file list, each told DO NOT POST TO GITHUB and to end with VERIFIED vs INFERRED lists. If the Agent tool is unavailable, run both passes yourself, one after the other. Either way, Step 3 verification is yours alone.
Step 0 — pin: BASE=<BASE_SHA>; HEAD_SHA=$(gh pr view <n> --repo <REPO_SLUG> --json headRefOid --jq .headRefOid). Read files only at a ref: `gh api "/repos/<REPO_SLUG>/contents/<path>?ref=$HEAD_SHA" --jq .content | base64 -d` or `git -C <REPO_ROOT> show origin/<default branch>:<path>` after `git -C <REPO_ROOT> fetch origin`.
Step 1 — gather: files, +/- counts, the PR body, the feature's acceptance items and brief (pasted below), and the ticket the brief names, if any (the issue tracker's get-issue tool, named in the profile's Tools). Match the file list against the UI paths the project brief names under Review lanes (a folder prefix or a glob), as helm:review-pr-full Step 1 does: a match means the design lane applies.
Pass A (production code / feature alignment): follow the helm:review-pr-ticket command for production files only, with helm:code-style and helm:refactor-with-guru loaded. Questions: does the change do what the feature's acceptance and brief ask; the risks in <SENSITIVE_AREAS> and the ones the project brief's Principles heading names for this pass (for example authorization, input validation, backward compatibility of a public API); fail-open paths; blast radius. End with the lanes table for goal, architecture, correctness and conventions, plus design when Step 1 matched a UI path, scored on the scales below.
Pass B (test quality): follow the helm:review-pr-tests command for test files only, judging every test with helm:test-policy — would it fail with the production change reverted (§4); fixtures from the real shape (§3); a test for every promise in the PR body (§3); an unhappy path for each rule, security-critical code first (§2). Also: deleted coverage still needed; tiers CI runs at HEAD_SHA. End with the lanes table's tests row, scored on the scales below.
Lanes and scales (helm:review-pr-full Appendix C, pasted): <Appendix C>
Step 3 — verify every finding from both passes against HEAD_SHA before it enters the verdict; drop or downgrade what does not hold.
Step 3b — fold: join both passes' rows into one table (a score changes only where Step 3 overturned its finding, and its reason says so), then run `python3 -I <LANES_SCRIPT> [--design] <<'EOF'`, the table, `EOF`; --design only when Step 1 matched a UI path. Return the table as `Lanes:` and the script's output on `Score: <verdict> · mean quality <m> · composite risk <c>`.
Also read every comment the project's review bot (project brief) left on the PR and list each with your own REFUTED | PARTLY | CONFIRMED.
Map: request changes, or the script's changes needed → Request Changes.; approve with nits → Approve. with P2–P4 lines; approve → Approve. Your verdict is the stricter of your findings and the script.
DO NOT POST ANYTHING TO GITHUB. Read-only. Return the verdict schema plus the bot-comment list. Its gate lines: one `Gate: <acceptance item id> — <pass|fail> — <HEAD_SHA>` for every acceptance item of the feature, each judged at HEAD_SHA.
```

## PR — fixer `pr-fixer-r<N>-<ID>` (`helm:developer`)

Dispatch: `Agent(subagent_type: helm:developer, name: "pr-fixer-r<N>-<ID>", model, effort)` from the classifier, run on this brief with the round's findings as its `acceptance`.

```
Round <N> on PR #<n>. Worktree <WORKTREE>.
## Findings to act on
<pr-reviewer P0–P1 lines; P2–P4 lines marked "your call">
## Bot comments
<each review-bot comment with the reviewer's REFUTED | PARTLY | CONFIRMED and the thread id>
Open the cited code before deciding. Fix CONFIRMED and PARTLY items in one batched commit with tests first where behavior changes, chosen with helm:test-policy. Reply on each bot thread per helm:pr-review-replies (the forge's reply-to-review-comment tool, profile Tools, or `gh api`): verdict first clause, mechanism named, ultrashort. Do not push; the orchestrator pushes once for this round after `<CHECK_CMD>`.
Return the worker schema with the commit sha and the list of threads replied to.
```

After the fixer returns: `cd <WORKTREE> && <CHECK_CMD>` (quote it) → `git -C <WORKTREE> push` → re-dispatch `pr-reviewer-<ID>` (`SendMessage` to continue it) → record its gate evidence at the new HEAD_SHA → repeat until `Approve.` with no `P0`/`P1`. Each push is one bot round, against the budget the project brief's Review bot heading gives, if any; the orchestrator's nine internal rounds happen before a push.

## PR — review comment (orchestrator, only when the profile has a Review comment section)

The repository may be public, so the comment is: no names of people, no local paths, no secrets.

Add these lines to the `pr-reviewer-<ID>` brief:

```
Your return also becomes a public PR comment, which the orchestrator posts; you still post nothing. No names, local paths or secrets in what follows, and any @word in backticks.
- In each lanes row the Quality Why cell is the sentence the comment shows: one plain sentence, then `Check: <what a person should look at>` when there is something.
- Return `Comment findings:`, one line for each finding of this round and of every earlier round: - P<0-4> · <what breaks> · `file:line` · **open** (or **fixed** in <sha>, or **refuted**: <why>); leave out `file:line` when there is none. No line when there is no finding.
```

After each PR review round — the verdict accepted by the Advance rule and its gate evidence recorded, before the fixer is dispatched or §6 runs:

1. Write the verdict's `Lanes:` table to `<RUN_DIR>/pr/lanes-r<N>.md` and its `Comment findings:` lines to `<RUN_DIR>/pr/findings-r<N>.md`, as returned. Read both for names, local paths and secrets.
2. Print the comment and lint it. `--design` goes by the same UI-path match as the reviewer's Step 1; `--review` is `approve` for `Approve.` and `request-changes` for `Request Changes.`:

   ```sh
   gh pr view <n> --repo <REPO_SLUG> --json comments --jq '.comments[] | select(.viewerDidAuthor) | .body' > <RUN_DIR>/pr/comments.md \
     && python3 -I <LANES_SCRIPT> [--design] --comment <RUN_DIR>/pr/findings-r<N>.md --previous <RUN_DIR>/pr/comments.md \
          --sha <HEAD_SHA> --review <approve|request-changes> < <RUN_DIR>/pr/lanes-r<N>.md > <RUN_DIR>/pr/comment-r<N>.md \
     && <PR_BODY_LINTER> < <RUN_DIR>/pr/comment-r<N>.md
   ```

   The round number and every "(was …)" come from your last comment's hidden line: type no number. On a refusal or a lint hit, fix the file it names and print again; never edit the printed comment. After correcting a damaged hidden line in `comments.md`, print again from the `python3` command on, since the first command downloads `comments.md` again.
3. Post it, wrapped in `harness act` like every push (`helm:harness-log`): `--kind github-comment --target "<REPO_SLUG> PR #<n> review comment r<N>"`, `--status requested --bottom-line "…"`, then `gh pr comment <n> --repo <REPO_SLUG> --body-file <RUN_DIR>/pr/comment-r<N>.md`, then its outcome (which takes `--bottom-line` too) with the comment's URL as the receipt. When the outcome is unknown, read the PR's comments before posting again.

A posted comment is never edited: a correction shows in the next round's comment.

When the head moves after a review, a merge of the default branch included, post a short round for the new head: resume `pr-reviewer-<ID>` on the delta (its review may be one line; its `Lanes:` table keeps the scores the delta does not touch), record its gate evidence at the new head, and post it as above.
