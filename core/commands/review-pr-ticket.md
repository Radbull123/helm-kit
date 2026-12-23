---
name: Review PR against Ticket
description: Review a PR against its Helm feature (title and acceptance) or, when it maps to none, its ticket, and against the codebase — verifies alignment, semantic correctness, readability, and performance regression risk, then reprioritizes findings via the senior-code-reviewer agent. Outputs P0-P4 findings in chat, ends with a For Helm block of evidence the lead can record, and, on approval, posts the findings as a draft GitHub review.
---

# /helm:review-pr-ticket

> Project values (`<REPO_SLUG>`, `<REPO_ROOT>`, `<TICKET_PREFIXES>`) come from the Values section of the profile of `helm:ai-development-workflow` — the file `profile.md` beside that skill's SKILL.md. Read it before you start. A value the profile does not give is asked of the user once, not guessed. `<TICKET_PREFIXES>` is read only by Step 2's ticket fallback, which still matches ticket keys.
>
> The command also runs standalone, for a person reviewing any PR. It finds a Helm feature when the project has one and writes no record itself.

Review a pull request against its Helm feature, or its ticket when it has none, and the codebase. Checks that the PR actually delivers what the feature's acceptance (or the ticket) asked for (summary coherence, description alignment, comment follow-ups) and that the change is technically sound (semantic correctness, readability, performance regression risk, blast radius via grep + targeted file reads). Findings are expanded and reprioritized by the `code-review:senior-code-reviewer` agent, printed in chat as a single P0–P4 report that ends with a For Helm block, then — on user approval — posted to the PR as a **draft (pending) GitHub review** so they can be reviewed and submitted from GitHub.

## Usage

```
/helm:review-pr-ticket <pr-url-or-number>
```

**Examples:**
```
/helm:review-pr-ticket https://github.com/<REPO_SLUG>/pull/123
/helm:review-pr-ticket 123
/helm:review-pr-ticket 123 --repo <REPO_SLUG>
```

If only a number is provided, default repo is `<REPO_SLUG>`. For a PR in any other repository, pass `--repo <owner/name>` or a full URL.

## Scope

This command reviews the PR **against its feature or ticket** and the production code — not the tests. For test-only review use `/helm:review-pr-tests`, which judges them with `helm:test-policy`. For a general senior-level code review with no ticket context, use the `code-review:senior-code-reviewer` agent directly or `/review`.

## Core Principle: Alignment With The Feature Or Ticket, Then Technical Quality

A PR is not "done" because the code compiles and the tests pass. It is done when it does what the feature's acceptance (or the ticket) asked for, nothing more, nothing less — and doesn't quietly break something else. Step 2 defines "the ticket" below as that ground truth. Before every finding, ask:

- **Does the ticket say to do this?** Scope creep and missing asks are the two most common drift modes.
- **Would the ticket's reporter consider this fix acceptable?** Comments on the ticket often refine or narrow the original ask — check them.
- **Could this change break something not in the diff?** Grep the repo for callers / importers of every symbol whose signature or semantics changed — a green diff doesn't guarantee a green call site.
- **Is this the simplest change that satisfies the ticket?** Harder-to-follow code that also happens to fix the bug is still a cost.
- **Is it at least as fast as what was there before?** A "correct" change that regresses a hot path is a net loss.
- **Does this code already exist somewhere?** New helpers, mappers, validators, retry wrappers, etc. routinely duplicate a utility that already lives in the project's shared modules, or a sibling package. A duplicated implementation is a future divergence bug — flag it.
- **Does this change leave the structure worse than it found it?** A diff that works but introduces a code smell or SOLID violation — or over-engineers with an unneeded pattern/abstraction — is a maintainability cost the next change pays. Validate the changed code against the `helm:refactor-with-guru` shape (refactoring.guru smell catalog + SOLID, OOP-first, behavior-preserving), flagging only what the **diff itself** introduces or materially worsens.

## Reference Conventions

Before flagging anything, load context from:

1. **Code-style baseline (stack-aware)** — load the `code-style` skill **before** writing any suggestion or judging stylistic findings. It's the cross-language write-time baseline; apply its rule file for the PR's language (`rules/<language>.md`) on top of the shared `rules/common/` (names encode role, human comments, named magic numbers, named-result-over-positional-tuple) and the **don't-churn** rule. Where a formatter or linter owns the mechanical layer (formatting, imports, unused code, floating promises), don't flag what it or CI already catches. Suggestion blocks must follow the applicable rules.
2. **Refactor-with-guru lens** — the structural-quality dimension (3f) loads `helm:refactor-with-guru` and its code-smell index (the code-smell / SOLID / pattern roadmap). That skill — not this command — owns the catalog; the review just *applies its shape* to the diff. The idiom check is language-specific: its idiom reference for the PR's language (`references/<language>-idioms.md`). Behavior-preserving only: a structural finding never asks to change what the code does (that's dimension 3c).
3. **Feature, then ticket** — Step 2 reads the feature's title and acceptance from the module's memory, and falls back to the project's way to fetch a ticket by id (the same one `/helm:review-pr-tests` uses).

   > *Profile section **Tools** names the tracker call for the fallback and for a ticket named in a feature's brief, and the forge. Where it names none, use the integration the session offers.*
4. **Sibling command** — `/helm:review-pr-tests` for the priority rubric and finding template (kept identical across both commands so output is consistent). It carries the same refactor-with-guru lens, applied to test code.
5. **Code research** — use the built-in `Grep` and `Read` tools against the local checkout (`<REPO_ROOT>`). Verify callers / impact by grepping the symbol name across the relevant tree before claiming something is breaking: the package or app that owns the change, plus the project's shared packages and sibling packages.

   > *Profile section **Stack conventions** adds to the trees searched here and to Step 4b's conventional locations, naming where each stack keeps its shared code and its sibling packages. It cannot narrow either search.*

## Execution Workflow

### Step 1: Fetch the PR

```bash
gh pr view <pr_number> --repo <repo> --json state,isDraft,title,body,headRefName,headRefOid,files,url
gh pr diff <pr_number> --repo <repo>
```

Verify:
- PR is `OPEN` and not a draft — abort with a one-line message otherwise.
- Capture `headRefOid` — required for every finding's GitHub line link.
- Capture `files` — the scope for blast-radius lookups in Step 4.

### Step 2: Find the feature, else the ticket

The unit of work in Helm is a feature, so the feature comes first and the ticket second. A PR that maps to a feature is reviewed against the feature's title and acceptance. One that maps to none falls back to its ticket, which is all this step does in a project without Helm.

**2a. Find the feature.** Scan these in order and use the first match:

1. `headRefName` (`team-start` names a feature's branch `<feature-id>-<slug>`, for example `PROJ-042-writers`)
2. PR title (`<feature-id>: <title>`)
3. PR body

Pattern: `[A-Z]+-[0-9]{3}`. A match is a feature id only when its prefix is the `feature_prefix` of a module in the project's memory:

```bash
grep -l '"feature_prefix": "<PREFIX>"' <memory>/modules/*/roadmap.json
```

`<memory>` is the memory folder at the project root, the one `harness status` names. In a project with no `harness/` and no `.harness/`, skip 2a and 2b. A key whose prefix no module owns is a ticket key and goes to 2c; a feature id is never fetched from the tracker.

**2b. Read the feature** from its module's memory, read-only:

- `<project>/harness/bin/harness status <module>` for the feature's title, status and iteration.
- `modules/<module>/roadmap.json` for the feature's `acceptance`. A feature with none of its own is held to its iteration's `acceptance`.
- `harness brief <module> --topic <feature id>` for the brief. When it names a ticket, fetch that ticket as 2c does: its comments can narrow or refine the acceptance. The ticket is context here, not the entry point.

The feature's title and acceptance items are the ground truth for the rest of this command. Wherever it says "the ticket", read that ground truth: the feature's acceptance when 2b ran, else the ticket 2c fetched.

**2c. No feature: find and fetch the ticket.** Scan `headRefName`, then the PR title, then the PR body, and use the first match of `(<TICKET_PREFIXES>)-\d+`. Extend the prefix list if the PR's team uses a different one, and log which prefix matched.

Fetch the ticket with the tool the profile's **Tools** section names: id, title, state, description, priority, url and labels. Save the result to `/tmp/ticket-<TICKET_ID>.json`. Then fetch the full comment thread (the primary fetch sometimes truncates comments) and save it to `/tmp/ticket-<TICKET_ID>-comments.json`.

> *Profile section **Tools** replaces the fetch. It names the call or command that fetches a ticket and lists its comments; where it names none, use the tracker integration the session offers.*

**2d. Neither found:**
- Emit a single P1 finding: "PR names neither a Helm feature nor a linkable ticket in branch, title, or body."
- Skip Steps 3a, 3b, and the ground-truth-dependent portion of Step 4. Proceed with Steps 3c–3f, Step 4 (blast-radius + reuse pass), and Step 5.

**2e. Ticket error handling:**
- `401 Unauthorized` → the tracker credentials are missing. Skip ticket-dependent checks, note it in the report header, continue.
- `404 Not Found` → wrong key. Skip ticket-dependent checks and note it.
- Timeout → skip and note.

### Step 3: Parallel verification subagents

Spawn all six subagents **in a single message** (multiple Agent tool uses in one response — this is the only way to get actual parallelism). All six are `subagent_type: "general-purpose"`.

Each subagent's prompt must include:
- PR URL, `headRefOid`, repo owner/name
- The full PR diff (from Step 1) and the list of changed file paths
- The feature's title and acceptance items, or the ticket JSON and comments JSON, plus the ticket JSON when the feature's brief names one (for 3a, 3b only — 3c, 3d, 3e, 3f don't need them)
- The finding template from Step 6 — verbatim, so their output is drop-in
- The priority rubric from Step 6
- **Code-style baseline (stack-aware)** — instruct the subagent to load `code-style` and apply its rule file for the PR's language (`rules/<language>.md`) over the shared `rules/common/` before producing any suggestion block. Suggestion code must follow it. Where a formatter owns mechanical formatting, don't flag it. The "don't churn" rule applies: don't generate findings that only re-type existing style on lines the PR didn't touch.
- **Refactor-with-guru lens (3f only)** — instruct the 3f subagent to load `helm:refactor-with-guru` and its reference index first, then apply the skill's shape: diagnose in fundamentals (responsibilities / cohesion / coupling / the specific SOLID violation), name the refactoring.guru smell family, and propose the **smallest behavior-preserving** move. It must honour the skill's two guardrails — **YAGNI** (over-engineering is itself a smell: flag a pattern/abstraction added with no concrete need already in the code) and the **idiom check** (the skill's idiom reference for the PR's language — prefer the lighter idiom, such as a function, a lookup table, a union type or a protocol, over class-hierarchy ceremony). It flags only smells the **diff introduces or materially worsens** (don't-churn — never pre-existing smells in untouched code), never proposes behavior changes (that's 3c), and defers cross-repo duplication to Step 4b.
- A cap of **8 findings per agent**, ordered by priority

| # | Focus | Ask the agent to check |
|---|-------|-------------------------|
| **3a** | Title ↔ description coherence | Does the feature's (or ticket's) *title/summary* accurately reflect its acceptance (or body)? Does the PR description match what either of them promises? Flag summary/description drift, and flag PRs whose description doesn't actually describe the ask. |
| **3b** | PR changes ↔ acceptance, requests & comments | Does the diff address every acceptance item (or every explicit ask in the ticket body **and** the comment thread)? Surface missed asks, out-of-scope additions nobody requested, and follow-ups the author acknowledged in comments but didn't implement. For a feature, end with one line per acceptance item: `pass`, `fail` or `not shown`, each with the `file:line` that decides it. |
| **3c** | Semantic correctness | Does the code do what the ticket asks? Look for off-by-one errors, inverted booleans, wrong branch taken, missing edge case inside the stated scope, silent swallowing of errors the ticket explicitly mentioned. |
| **3d** | Readability | Is the diff hard to follow? Unclear names, deep nesting, comment-code mismatch, logic split across files for no reason, parameters whose purpose isn't obvious from the signature, dead intermediate variables. |
| **3e** | Performance regression risk | Could this change be *slower* than what was there before? N+1 introduction, removed caching, broader query scope, synchronous I/O added to a hot path, switch from set/dict lookup to list scan, unbounded loop. Compare against the **pre-change** code, not a theoretical ideal. |
| **3f** | Structural quality — refactor-with-guru lens | Does the diff introduce a code smell or SOLID violation a behavior-preserving refactor should fix — *or* over-engineer (a pattern / abstraction / class hierarchy with no concrete need in the code)? Diagnose in fundamentals first, name the refactoring.guru smell family (Bloaters, OO-Abusers, Change-Preventers, Dispensables, Couplers), propose the smallest behavior-preserving move. Typical bands: **P2** maintainability cost; **P1** if it will force shotgun-surgery on the next change; rarely above. Honour don't-churn (diff-introduced smells only) and defer cross-repo duplication to Step 4b. |

**Why not use `code-review:senior-code-reviewer` here?** It is reserved for Step 5. Using it as one of the parallel checks would conflict with the reprioritization pass and is likely to return a different output schema.

### Step 4: Main-agent blast-radius & reuse pass

This step stays in the main agent because it relies on `Grep`/`Read` against the local checkout — those tools are most efficient invoked directly rather than through a subagent.

#### 4a. Blast radius for changed / removed symbols

For each function or class in the diff where the signature or semantics changed:

1. `Grep` for the symbol name across the owning package's tree and the project's shared directories. Use word-boundary regex (`\bSymbolName\b`) so partial matches don't dominate.
2. `Read` each non-test hit and confirm whether it's a real caller (`SymbolName(...)`, `from … import SymbolName`, attribute access) or an unrelated string match.
3. If a public method's signature changed, also `Grep` the containing module's path (`from <module> import`) to enumerate importers.
4. For any **renamed or removed** function, `Grep` the **old** name before accepting the removal — and confirm any companion PR exists in the other packages or repositories that depend on it.

#### 4b. Reuse / duplication assessment (mandatory for every newly added symbol)

A common avoidable defect in PRs is a new helper that duplicates something the codebase already exposes. Treat this as a required check, not an optional one.

For **every newly added** function, class, mapper, validator, retry wrapper, date/currency util, dataclass, or data model in the diff:

1. **Exact-name search** — `Grep` for the new symbol name across the repo. A hit elsewhere usually means the author re-implemented an existing thing.
2. **Verb-noun / synonym search** — `Grep` for likely alternative names (e.g. for `merge_accounts` also try `combine_accounts`, `dedupe_accounts`; for `normalize_email` also try `clean_email`, `canonical_email`). Cover the obvious naming variants the author may have missed.
3. **Behavioral search** — if the new code's body is short and recognizable (e.g. a unit conversion, a retry loop, a chunking helper, a "build payload" mapper), grep for a few signature substrings of the implementation: a literal constant, a distinctive method chain, an exception type. Two independent matches in the same module or the project's shared code strongly suggest reuse exists.
4. **Conventional locations** — even if searches miss, manually `Read` the canonical spots before clearing:
   - the project's shared code: its utility, helper and mapper modules, shared libraries, and the public APIs of sibling packages
   - the owning package's library and source directories; check for an existing validation schema / query / util before a new one
   - the file's own module — sometimes the duplicate is 30 lines above the new code.
5. **Class hierarchy** — for new classes, `Grep` for likely base classes or shared abstractions (a base entity, mapper or client) and `Read` them to check whether a subclass already covers this case.

When a candidate match is found, do **not** rubber-stamp a P3. Decide between:

| Verdict | Priority | Criteria |
| --- | --- | --- |
| **Drop-in replacement exists** — same signature, same semantics, idiomatic for this codebase | **P0** if the duplicate diverges in behavior (silent bug risk) · **P1** otherwise | Cite the existing symbol with file:line and propose deleting the new code in the suggestion block |
| **Near match** — covers 80%+ of behavior but needs a small extension or a new kwarg | **P1** | Suggestion: extend the existing helper instead of forking it |
| **Same domain, different shape** — solves a related problem but isn't a substitute | **P3** | Note it so the author is aware, don't block on it |
| **No match after the searches above** | not a finding | Move on |

Anchor the finding to **both** the new code (in the diff) and the existing utility (file:line outside the diff). A reuse finding without a pointer to what it should reuse is unactionable and gets dropped.

#### 4c. Priority examples for Step 4 findings

- **P0** — signature change whose callers include a different service; new code silently diverges from an existing helper that callers already depend on
- **P1** — new code duplicates an existing utility (drop-in or near match); rename without a deprecation shim where grep turns up external callers
- **P2** — removal leaves dead callers (test code only — prod is already updated)
- **P3** — broad refactor in a file with >20 importers (worth noting even when safe); same-domain helper exists but isn't a true substitute

If the grep pass turns up no hits but you're not confident the symbol is truly orphan (e.g. dynamic dispatch, string-based registration, generated SDK clients), do **not** invent a P0 — note it inline as "blast radius not verified (dynamic-dispatch / generated code path)" under a P3 finding.

### Step 5: Senior-code-reviewer reprioritization pass

Invoke the senior-code-reviewer via the Agent tool:

- `subagent_type: "code-review:senior-code-reviewer"`
- `description: "Expand + reprioritize PR-vs-ticket findings"`
- `prompt:` must contain all of the following:

  1. The **full list of findings** gathered from Step 3 (all six subagents, 3a–3f) and Step 4 (blast-radius + reuse pass), in the exact template the subagents produced. When deduplicating, note that 3f (structural smells) and 3d (readability) can overlap — collapse a shared root cause into one finding, keeping the catalog-grounded structural framing.
  2. The **PR diff** and **`headRefOid`** for GitHub link generation.
  3. **Code-style baseline directive (stack-aware)**: "Before producing or rewriting any suggestion block, load `code-style` and apply its rule file for the PR's language over the shared `rules/common/` (a formatter owns formatting — don't flag it), honoring the don't-churn rule."
  4. **Explicit remapping instruction**, verbatim:

     > Expand this set: add any critical issues missed by the parallel analyzers — security, correctness, or architectural concerns. Reprioritize the combined list using the P0–P4 rubric below, **not** your default CRITICAL/HIGH/MEDIUM/LOW scheme. Deduplicate findings that point at the same line range with the same root cause. Track each finding's priority internally (it drives ordering and the header counts); the **Review output** passed with this prompt say whether it appears in a finding's title or body, and by default it does not. Write each finding **human-readable**: a plain-English lead, bold **Risk:** / **Fix:** mini-labels for the punchline, a suggestion block only when it concretely helps, and a light `NIT:` tag for trivial ones. Follow the same **Review output** on praise and footers. Return the merged list using this exact per-finding template:
     >
     > ````
     > ### <gh_pr_related_lines_link> <short title of the issue>
     >
     > <Plain-English what's wrong, 1-2 sentences — everyday terms, no internal jargon.>
     >
     > **Risk:** <what breaks / bites if this ships as-is — one line.>
     > **Fix:** <the concrete change — one line.>
     >
     > <Optional suggestion — only when a snippet concretely helps:>
     > ```<language>
     > // fence in the PR's language
     > ```
     > ````
     >
     > **P0** correctness-breaking or ticket-blocking · **P1** major (missed ticket request, clear perf regression) · **P2** medium (readability; edge-case correctness risk) · **P3** minor (naming, duplicated utility) · **P4** trivial (typos, formatting). Keep each finding body under ~80 words. Alongside the rendered list, return a parallel JSON-style array `[{priority, file, start_line, end_line, summary}]` keyed in the same order so the caller can post the findings to GitHub.

  5. The profile's **Review output**, verbatim, or a line saying there are none.

The remap instruction is **load-bearing** — the agent's default output uses CRITICAL/HIGH/MEDIUM/LOW and the wrong finding header format. Do not drop or paraphrase it.

### Step 6: Emit the final chat report

**Header:**

```
## PR Review: #<pr_number> <pr_title>
Feature: <feature-id> — <feature_title>  (Module: <module>, Status: <status>)
Reviewed <N> file(s). Found <X> findings (P0: a, P1: b, P2: c, P3: d, P4: e).
```

When Step 2 found no feature, the second line is `Ticket: [<TICKET_ID>](<ticket_url>) — <ticket_title>  (State: <state>)`. If the ticket couldn't be fetched, it is `Ticket: not found — <reason>`; if neither exists, `Feature and ticket: none found`.

**Per-finding template** — the **human-readable** shape; use it exactly. **No priority prefix in the heading**, plain-English lead, bold **Risk:** / **Fix:** mini-labels, suggestion only when it helps (a light `NIT:` title tag is fine for trivial):

> *Profile section **Project brief**, heading **Review output** (the workflow profile's), sets how findings are written and posted: the writing style, whether `P0`–`P4` appear in a finding's text, whether praise is allowed, any footer, and whether a review is left pending or submitted. Without it: plain English, problem first, active voice, short sentences; priority drives ordering and the header counts and stays out of finding titles and bodies; no praise or thanks; no footer; a review is left pending, never submitted.*

````
### <gh_pr_related_lines_link> <short title of the issue>

<Plain-English what's wrong, 1-2 sentences — everyday terms, no internal jargon.>

**Risk:** <what breaks / bites if this ships as-is — one line.>
**Fix:** <the concrete change — one line.>

<Optional suggestion — only when a snippet concretely helps:>
```<language>
// fenced in the PR's language — illustrative, not a patch
```
````

**Link format rules** (identical to `/helm:review-pr-tests`):
- Use the full `headRefOid` SHA — never `main` or a branch name.
- Link text: `<filename>:L<a>-L<b>` — relative filename only, not the full path.
- Cited range should include ≥1 line of context before and after the problem line so the GitHub preview shows enough to understand the issue.
- Repo in the URL must match the PR's repo.

Example title:
```
### [sync.go:L88-L97](https://github.com/<REPO_SLUG>/blob/<headRefOid>/internal/sync/sync.go#L88-L97) Missed ticket ask — the retry path still returns the first error
```

**Ordering:** priority (P0 first — tracked internally, even though it's no longer in the heading), then file path alphabetical, then start line ascending. Priority is still surfaced via the header counts at the top of the report.

**If all findings are P3 or below**, state that explicitly at the top of the list: `No blocking issues found. Noted <n> minor items below.`

### The For Helm block

When Step 2 found a feature, the report ends with this block. The command never runs `harness` itself: the lead turns the block into evidence on the feature. Leave it out when no feature was found.

```
### For Helm
Feature: <feature-id> (module <module>) · reviewed at <headRefOid> · <pr_url>

| Acceptance item | Result | Decided by |
|---|---|---|
| <AC-id: text> | pass / fail / inconclusive | <file:line, or why it is not shown> |
```

Each row is one `harness evidence <module> --feature <feature-id> --criterion "<AC-id>" --checker "review-pr-ticket" --artifact-rev <headRefOid> --result <result> --ref <pr_url> --bottom-line "<the verdict first, 1-3 sentences>"`. `pass` needs the code at `headRefOid` read and found to deliver the item. `fail` needs a P0 or P1 finding against it. `not shown` is `inconclusive`, never `pass`. The block says nothing about the feature's status: setting it is the lead's, through `harness`.

### Priority rubric (shared with `/helm:review-pr-tests`)

| Priority | Meaning | Example findings |
|----------|---------|------------------|
| **P0** | Correctness-breaking or ticket-blocking | Change doesn't do what the ticket asks; breaks downstream callers found via grep; potential data loss; security regression |
| **P1** | Major | Misses an explicit ticket request or comment follow-up; clear performance regression vs. pre-change code; brittle assumption (mutation in shared state, race) |
| **P2** | Medium | Readability hurts review (deep nesting, unclear names); small correctness risk under specific edge cases; removed caching with modest hot-path impact |
| **P3** | Minor | Naming drift; duplicated utility already available in the repo; stylistic inconsistency with neighbours |
| **P4** | Trivial | Typos; formatting; unnecessary comments |

When two priorities could apply, pick the higher one. Split crossing-category findings into separate entries so each gets its proper priority.

### Step 7: Post findings as a draft GitHub review (gated by user approval)

After printing the chat report, ask the user once — exactly one prompt, then act on the reply:

> Post these N findings as a draft (pending) GitHub review on PR #`<pr_number>`? [yes / select `<indices>` / no]

- `yes` → post every finding.
- `select 1,3,5` → post only the listed entries (1-indexed against the printed order).
- `no` (or no reply in the same turn) → stop.

On approval:

1. **Create a pending review** — do not submit it, unless **Review output** says otherwise. This leaves the review in draft state so the user can review/edit each comment on GitHub before publishing.

   Use the GitHub MCP server's `pull_request_review_write` (under whatever server prefix this session exposes it) with `method: "create"`, `pullNumber: <n>`, `owner` + `repo` from Step 1, `commitID: <headRefOid>`, and `event: "PENDING"` (omit any body — comments are added in the next call). Capture the returned review ID.

2. **Add one pending comment per approved finding**, anchored to its file/line range:

   For each finding, call `add_comment_to_pending_review` with `pullNumber: <n>`, `path: <file>`, `line: <end_line>`, `startLine: <start_line>` (only if `start_line != end_line`), `side: "RIGHT"`, `subjectType: "line"`, and `body: <finding body — the same human-readable shape as the chat output: plain-English lead + **Risk:** / **Fix:** mini-labels, written to the **Review output**>`.

   Include the **optional** suggestion code block only when a snippet concretely helps; wrap it in a GitHub ```` ```suggestion ```` fenced block when (and only when) the fix is a literal line replacement GitHub can apply in one click, otherwise a normal code block.

3. **Do not call `submit_pending`** (unless **Review output** says otherwise). The review stays as a draft on GitHub. The user submits it manually after final inspection.

4. Print one short confirmation line:

   ```text
   Draft review created on PR #<pr_number> with <X> pending comments — open <pr_url>/files to inspect and submit.
   ```

5. On failure (auth error, line outside the diff, file not in the PR), drop **only** the offending comment, log a one-line note (`Skipped <file>:L<a>-L<b> — <reason>`), and continue with the rest. Do not abort the whole posting step over a single bad anchor.

## Output Constraints

- **Chat first, GitHub draft second — only with consent.** Always emit the chat report in Step 6 before asking about GitHub posting. Never create or submit a published review unless **Review output** allows it; by default the GitHub artifact is a **draft / pending** review only. The For Helm block stays in chat; it is not posted.
- **Write no Helm record.** The memory is read-only here: no `harness` write, no edit under the memory folder.
- **Cite before claiming.** Every finding must anchor to a specific file and line range in the diff, or to a grep / file-read result outside the diff. Unanchored claims are dropped.
- **Human-readable findings.** Plain-English lead + bold **Risk:** / **Fix:** mini-labels, written to the **Review output** (by default priority is surfaced via header counts + ordering only, with no praise phrases); a suggestion block only when it concretely helps.
- **Do not re-review the tests.** Whether the PR has the tests it needs is `helm:test-policy`'s question, and `/helm:review-pr-tests` asks it. If tests look wrong, stop and tell the user to run that command instead of expanding scope here.
- **No footer or emojis** unless **Review output** asks for them.
- **Suggestions are code-level fixes.** Where the profile's **Project brief**, heading **Tests**, says CI owns the test tiers, never suggest running them locally.


## Anti-patterns to call out specifically

These recur in PRs and should be flagged when the parallel subagents or the Step 4 grep pass spot them:

1. **Feature or ticket says "do X", PR also does Y** — Y may be a good idea but belongs in a separate ticket. P1 if Y touches a different module than X.
2. **Reviewer comment on the ticket asks to narrow the fix, but the PR did the broader version anyway** — flag with a direct quote of the comment.
3. **Public function signature change** with at least one caller in another package or service (verified via grep) and no companion PR there — P0.
4. **New helper / class / mapper / model that duplicates code already in the repo** — see Step 4b for the required search procedure (exact-name grep, naming-variant grep, behavioral grep, conventional locations, class hierarchy). Drop-in replacement = P0/P1; near match = P1; same-domain different shape = P3. Always cite the existing symbol's file:line.
5. **Added N+1 query** (loop body calls a service/DB) where the pre-change code did a batched call — P1 perf regression.
6. **Silent error swallowing** (an empty catch block, an ignored error return) where the ticket explicitly describes an error scenario — P0.
7. **Rename without a deprecation shim** for a function that grep shows has callers outside the diff — P0.
8. **Deep conditional pyramid replacing a previously flat function** — P2 readability regression, call it out even if behavior is correct.
9. **Diff introduces a code smell or SOLID violation** (`helm:refactor-with-guru` lens) — a new God class / Long Method, a method with feature envy reaching into another object's data, a data clump that wants a value object, a type-switch / `if-elif` chain a polymorphic dispatch would flatten, an SRP violation mixing two responsibilities in one unit. Diagnose in fundamentals, name the refactoring.guru smell, propose the smallest behavior-preserving move. P2 normally; P1 if it will force shotgun-surgery on the next change.
10. **Over-engineering** (`helm:refactor-with-guru` lens) — a design pattern, abstraction layer, or class hierarchy introduced with no concrete need already present in the code (YAGNI), or class ceremony where a lighter idiom fits: a function, a lookup table, a union type or a protocol / data class instead of a class hierarchy (see the skill's idiom reference for the language — e.g. a Strategy class family that should be a lookup table, a class hierarchy for a closed set that should be a union type). Over-structuring is as much a smell as under-structuring — flag P2/P3 and propose collapsing to the simpler form.

## Related

- `/helm:review-pr-tests` — test-only PR review, shares the priority rubric and finding template.
- `helm:test-policy` — decides which tests a change needs; this command leaves that judgement to it.
- `helm:harness-log` — how the lead records the For Helm block as evidence, and who may write what.
- `helm:pr-review-replies` — companion skill for replying to inline reviewer comments after this command's draft review is published.
- `code-review:senior-code-reviewer` — the agent invoked in Step 5; usable directly for non-ticket reviews.
- `code-style` — the stack-aware write-time baseline used for style findings and suggestion blocks (its rule file for the PR's language over the shared rules).
- `helm:refactor-with-guru` — owns the code-smell / SOLID / pattern catalog (every GoF pattern has a leaf; a per-language idiom reference for the idiom check) the 3f structural-quality dimension applies; load it (and its `references/index.md`) when running or extending that dimension.
