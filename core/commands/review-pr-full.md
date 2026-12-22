---
name: Review PR Full
description: Run both PR review passes over one pull request in the project's primary repository at once — production code / feature-or-ticket alignment and test quality — as parallel sub-agents, then verify every finding against a pinned SHA before reporting. Outputs blockers / majors / nits in chat, ends with a For Helm block of evidence the lead can record, and offers to post the findings as a pending GitHub review.
---

# /helm:review-pr-full

> Project values (`<REPO_ROOT>`, `<REPO_SLUG>`, `<TICKET_PREFIXES>`) come from the Values section of the profile of `helm:ai-development-workflow` — the file `profile.md` beside that skill's SKILL.md. Read it before you start. A value the profile does not give is asked of the user once, not guessed. `<TICKET_PREFIXES>` is read only by Step 1's ticket fallback, which still matches ticket keys.
>
> The command also runs standalone, for a person reviewing any PR. It finds a Helm feature when the project has one and writes no record itself.

Review one `<REPO_SLUG>` pull request end to end by running the two existing review passes concurrently, then doing the work neither sub-agent can do for itself: checking their findings before they reach the author.

Two passes exist because they read the same diff with different eyes. `/helm:review-pr-ticket` asks "does this do what the feature (or ticket) wanted, safely?" `/helm:review-pr-tests` asks "would these tests notice if it didn't?" Run alone, each one reliably misses the other's half. Run together, they also disagree — and the disagreement is where the real findings usually are.

**The main agent's job is verification, not aggregation.** A sub-agent report is a set of hypotheses. Roughly a third of the confident-sounding ones are wrong in a way that matters — wrong mechanism, wrong severity, or true of code that no longer exists. Relaying them unchecked can post a false blocker. Budget most of your time for Step 3.

## Usage

```
/helm:review-pr-full <pr-url-or-number> [--post] [--tests-only|--code-only]
```

**Examples:**
```
/helm:review-pr-full https://github.com/<REPO_SLUG>/pull/123
/helm:review-pr-full 123
/helm:review-pr-full 456 --post
```

Repo defaults to `<REPO_SLUG>`. The standing checks (Appendix B and the profile's) are written for the project's own stack: on a PR in another repository, run only the ones that apply and say which you skipped.

Default is report-in-chat, then ask before posting. `--post` skips the ask and creates the pending review directly; you still submit from the GitHub UI.

---

## Step 0 — Pin the baseline before reading anything

This step exists because a review read from a stale tree reports a wrong blocker with full confidence. The local `<REPO_ROOT>` checkout can lag behind `origin/main`, and a `grep` against its working tree reports an older state of the world with no indication that it is doing so.

```bash
cd <REPO_ROOT> && git fetch origin
BASE=$(git rev-parse origin/main)
HEAD_SHA=$(gh pr view <pr> --repo <REPO_SLUG> --json headRefOid --jq .headRefOid)
```

State both SHAs at the top of the report and reuse them for the whole task, so a push by someone else mid-review cannot move the numbers under you.

For the rest of the review, read files **only** at an explicit ref:

```bash
# a file as the PR has it
gh api "/repos/<REPO_SLUG>/contents/<path>?ref=$HEAD_SHA" --jq '.content' | base64 -d

# a file as main has it
git show "origin/main:<path>"
```

Never `Read` or `grep` the working tree for a claim that will appear in the review. If you catch yourself doing it, re-do the check at a ref before believing the result.

## Step 1 — Gather the PR facts once

Fetch metadata and the file list once in the main agent, then hand them to both sub-agents so neither burns turns rediscovering them and neither can disagree with the other about what the diff contains.

```bash
gh pr view <pr> --repo <REPO_SLUG> \
  --json state,isDraft,title,headRefName,headRefOid,author,body,additions,deletions,changedFiles,mergeable,mergeStateStatus,baseRefName
gh pr view <pr> --repo <REPO_SLUG> --json files \
  --jq '.files[] | "\(.additions)+ \(.deletions)- \(.path)"'
```

**Resolve the ask once.** Follow `/helm:review-pr-ticket` Step 2 here, in the main agent: scan the branch name, title and body for a Helm feature id (a prefix a module in the project's memory owns) and read its title and acceptance from that module's memory, read-only; with no feature, match a ticket key with `<TICKET_PREFIXES>` and fetch the ticket with the profile's **Tools**. Hand the result, feature or ticket, to both sub-agents. A feature id is never fetched from the tracker. Say in the report which one was found, or that neither was.

Note `mergeable` and `mergeStateStatus` now — `CONFLICTING` / `DIRTY` is frequently the visible symptom of a migration collision you will confirm in Step 3.

Split the file list into production files and test files (by the test-file naming in `helm:test-policy`'s profile, else the stack's usual pattern) and give each sub-agent its own half as explicit scope, plus the whole list for context. Overlap wastes tokens and produces duplicate findings you then have to de-duplicate by hand.

Then match the whole list against the UI paths the profile's **Project brief** names under **Review lanes** (each a folder prefix or a glob). A match means the design lane applies: A.1 scores it and Step 3b passes `--design`. No such heading, or no match, means no design lane.

## Step 2 — Dispatch both passes in parallel

Send both `Agent` calls in a **single message** so they run concurrently. On a 30-file PR each takes 7–14 minutes; sequential doubles the wall clock for no gain.

Use the two prompt templates in **Appendix A** below, filling in the PR facts from Step 1. Both carry the three things that go wrong when they are omitted:

- **Preload the style and refactor lenses.** `code-style` (with its shared and language rules) and `helm:refactor-with-guru` plus its code-smell index; the test pass also loads `helm:test-policy` and its profile, which judges every test. Without these a sub-agent invents its own house style and flags formatter-owned formatting.
- **Forbid posting.** Sub-agents must not touch GitHub. Two agents independently creating pending reviews on one PR produces a mess only you can untangle, and they cannot see each other's comments to avoid duplicating.
- **Demand the verified/inferred split.** Every claim must be labelled as read-at-a-ref or reasoned-from-context. This is what makes Step 3 tractable — without it you re-verify everything.

## Step 3 — Verify before you relay

Sub-agents return prose that sounds equally confident whether or not it is right. This step converts that into something you can put your name on. Work through it before writing a single line of the report.

**Re-verify every blocker yourself, at a ref.** Not the reasoning — the fact. Open the exact `file:line` the finding cites and read the identifier it names. A finding that survives this is yours; one that does not gets corrected or dropped. This is cheap: three or four `gh api` reads per blocker.

**Check the mechanism, not just the conclusion.** A finding can be right about *what* is broken and wrong about *why*, and acting on the stated reason then produces the wrong fix. An invented example: a finding blamed a retry wrapper for duplicate emails. The conclusion held, but the wrapper retries only on timeout; the duplicates came from the queue redelivering a message the consumer had already handled, two call sites away. Same symptom, different cause, different fix: an idempotency key in the consumer, not removing the retry. Trace the cited call path until you have seen the value used.

**Ask whether the behavior is deliberate.** Config and workflow files in a repository often carry long header comments explaining *why* they are shaped the way they are. A CI workflow file may state outright why its ordering is deliberate, and give the incident that motivated it. Read the file's own comments before calling its design a mistake. "This looks wrong" and "this is wrong" are separated by one file read.

**Test the negative before trusting a clean result.** When a sub-agent reports "no remaining readers", "nothing else affected", or "zero matches", run the same probe against a case you know is positive. A sweep that has never been seen to fire proves nothing. Write the probe portably: `\s`, `\b` and `\d` are not understood by every `grep -E` (use `[[:space:]]` and `[0-9]`), and unquoted shell variables split differently between shells.

**Look for findings that mask each other.** Fixing one can arm another. In an invented case, a feature flag defaulted to off, which hid a null dereference in the code behind it. Flipping the default on, the obvious fix for "the feature never turns on", would have armed the crash. When two findings touch the same artifact, say explicitly whether they must be fixed together.

**Get the CI claim right.** "Tests never ran" is a strong statement and easy to get wrong in both directions. `gh pr checks` showing only a preview deploy is not proof — where the project's CI posts a summary comment on the PR, it may report a full green suite. But that comment may also be stale. Compare its `updated_at` against the head commit's date:

```bash
gh api "/repos/<REPO_SLUG>/issues/<pr>/comments" \
  --jq '.[] | "\(.user.login) updated: \(.updated_at)"'
gh api "/repos/<REPO_SLUG>/commits/$HEAD_SHA" --jq '.commit.committer.date'
gh run list --repo <REPO_SLUG> --branch <headRefName> --limit 6 \
  --json headSha,name,conclusion,createdAt --jq '.[] | "\(.createdAt) \(.headSha[:8]) \(.name): \(.conclusion)"'
```

If the stats predate the head, say the tier has not run *at this revision* and name both SHAs. That is precise and defensible; "CI never ran" is neither.

**Re-verify every acceptance verdict.** When a feature was found, each sub-agent returns `pass`, `fail` or `not shown` per acceptance item. A `pass` is yours only after you read the cited code, or the cited test, at `$HEAD_SHA`. One you did not read stays `inconclusive`.

**Run the standing repository checks** in **Appendix B**, then the project's own. They recur on PRs that touch the same sensitive area and are mechanical enough to check the same way every time.

> *Profile section **Standing checks** adds to Appendix B with this project's own checks: the failure modes its tools and deploy order make recurrent. It does not shorten Appendix B, and a check a project has no use for is skipped by saying so.*

## Step 3b — Fold the lanes

Join both passes' lanes tables (Appendix C) into one table under one header. A score changes only when Step 3 overturned the finding behind it, and its reason then says so. Fold the table with the script of `helm:ai-development-workflow`, the skill whose `profile.md` this command reads; `<workflow-skill-dir>` is that skill's folder:

```bash
python3 -I <workflow-skill-dir>/scripts/review_lanes.py [--design] <<'EOF'
<the joined table>
EOF
```

Pass `--design` only when Step 1 matched a UI path. Keep the output verbatim. `verdict: changes needed` makes the review's verdict `request changes`; `a person must look` leaves the verdict to the findings, and the report says a person must look before a merge. Under `--code-only` or `--tests-only` one pass's lanes are always missing: skip the fold, and say so where the `### Lanes` section would stand.

## Step 4 — Triage by what actually breaks

"Blocker" gets overused, and an inflated blocker list trains the author to skim. Sort each surviving finding into one of three buckets and say which:

| Bucket | Test | Example |
|---|---|---|
| **Breaks what works today** | Behavior that functions now stops functioning, or starts being silently wrong | A job that used to report an error now reports success when it processed nothing |
| **New exposure** | Nothing regresses; a previously unreachable flaw becomes reachable | A permission check that tests the group but not the individual, now that the guarding branch is reachable |
| **Intent not achieved** | Nothing breaks; the change simply does not do what it claims | A retry wrapper added around a call whose error is already caught one level below, so it never retries |

The third bucket is where over-claiming happens. Before calling a finding a blocker, check whether anything depends on the thing that does not happen — a skipped migration on a nullable column that nothing reads breaks precisely nothing. Hold the "blocker" label for buckets one and two, and be willing to say a finding is real but harmless.

## Step 5 — Report

Lead with the verdict, never looser than Step 3b's fold. State both SHAs. Then blockers, then the rest, then what you checked and found clean — that last part is what tells the author which of their own worries they can drop. When a feature was found, end with the For Helm block.

```
## Combined review: #<pr> <title>

**Verdict: <request changes | approve with nits | approve>.** <One or two sentences: what is right about the PR, then what blocks it.>

Baseline `origin/main` @ <BASE>. Head <HEAD_SHA>. <N> files, +X/-Y. <mergeable state if not clean>.
Feature: <feature-id> — <title> (module <module>)    [or: Ticket: <id> — <title>, or: Feature and ticket: none found]

### Lanes

<the joined lanes table, then the script's output verbatim>

### Blockers — <verified how>

**1. <Short title>** — [`file.ts:L12-L18`](<permalink>)

<Plain-English mechanism, naming the identifier or count that decides it.>

**Risk:** <what reaches production if this ships>
**Fix:** <the concrete change>

### Worth raising — <verified or not>

<Compact list. Mark clearly which came from a sub-agent and were not independently confirmed.>

### Checked, no finding

<Short list. Include the things a reader would otherwise ask about.>

### For Helm
Feature: <feature-id> (module <module>) · reviewed at <HEAD_SHA> · <pr_url>

| Acceptance item | Result | Decided by |
|---|---|---|
| <AC-id: text> | pass / fail / inconclusive | <file:line you read, or why it is not shown> |
```

The command never runs `harness` itself: the lead turns each row into `harness evidence <module> --feature <feature-id> --criterion "<AC-id>" --checker "review-pr-full" --artifact-rev <HEAD_SHA> --result <result> --ref <pr_url> --bottom-line "<the verdict first, 1-3 sentences>"`. `pass` needs both passes to show the item and you to have read the code or test at `$HEAD_SHA` (Step 3). `fail` needs a blocker or major finding you verified against it. Everything else is `inconclusive`. The block says nothing about the feature's status: setting it is the lead's, through `harness`. Leave the block out when no feature was found.

Write findings in the project's writing style, with bold **Risk:** / **Fix:** labels.

> *Profile section **Project brief**, heading **Review output**, sets how findings are written and posted: the writing style, whether `P0`–`P4` appear in a finding's text, whether praise is allowed, any footer, and whether a review is left pending or submitted. Without it: verdict first, one topic per sentence, active voice, short sentences; priority rides in the ordering and the bucket, not in the text; no praise or thanks; no footer; a review is left pending, never submitted.*

Permalinks pin to `$HEAD_SHA`, never a branch name, and include a line of context either side of the cited range.

**Separate what you verified from what you did not.** A sub-agent finding you did not confirm is still worth surfacing — it just has to be labelled. "I have not independently verified this" costs one clause and preserves your credibility for the findings you did check.

## Step 6 — Offer to post

Report first, then ask, unless `--post` was passed. The For Helm block stays in chat; it is not posted. When posting:

Anchor each finding to the file and lines it concerns. **A line comment can only attach to a file in the diff** — GitHub rejects the rest. When the root cause lives outside the diff, either anchor to the file in the diff where the symptom shows up (usually better: it lands where the author is already reading) or carry it in the review body.

```
pull_request_review_write  method=create, commitID=$HEAD_SHA
add_comment_to_pending_review  path, startLine, line, side=RIGHT, startSide=RIGHT, subjectType=LINE
```

These are the GitHub MCP server's tools, under whatever server prefix this session exposes them. Span the full cited range so GitHub highlights the block. Leave the review **pending** — do not `submit_pending` — unless **Review output** says otherwise. Then tell the user to open **Files changed** and hit **Finish your review**, and remind them the body is empty if every finding ended up anchored inline.

Comment bodies follow the same **Review output** (plain English; a `NIT:` prefix is acceptable for trivia). A code suggestion only when a snippet genuinely helps.

## When the author pushes back

Expect it, and treat a refutation as information rather than a verdict on you. The author holds context you do not.

Open the code they cite, at a ref, before replying. If they are right, say which premise was wrong and why — naming the actual cause stops it recurring and is more useful to them than "fixed". If they are wrong, name the identifier, path, or count that decides it. Either way: one paragraph, verdict in the first clause, no bullets, no scaffolding, and cut it once more before sending.

A worked example, after a blocker turned out to rest on a stale read:

> You're right, and the premise was wrong for a dull reason: I read the timeout out of a branch I had checked out the day before, where it was 30 seconds. At the fetched SHA it is 90, so there is no blocker. My fault for not pinning the read to a ref before citing it.

## Output constraints

- Suggestions are code-level fixes. Where the profile's **Project brief**, heading **Tests**, says CI owns the test tiers, never suggest running them locally.
- Write no Helm record. The memory is read-only here: no `harness` write, no edit under the memory folder.
- Cite before claiming. Every finding needs a line range; every convention claim needs its source.
- No silent caps. If you bounded coverage — skipped a file, sampled, dropped a sub-agent's section — say what you left out.
- Skip nits a linter or the author's own next commit will catch.

## Related

- `/helm:review-pr-ticket`, `/helm:review-pr-tests` — the two passes this command dispatches. Use them directly for a single-slice review.
- `code-style` and `helm:refactor-with-guru` — the lenses both sub-agents preload.
- `helm:harness-log` — how the lead records the For Helm block as evidence.
- `helm:test-policy` — decides which tests a change needs and judges the ones it has; the test pass and Step 3's checks on test findings use it.


---

## Appendix A — sub-agent dispatch templates

Send both in one message. Substitute `<…>` from Step 1. Keep the scope split: each agent owns its half of the file list, and neither reviews the other's.

### A.1 — Production code / ticket alignment

```
Run the `/helm:review-pr-ticket` command workflow against <PR_URL>.

SETUP, in order:
1. Read and follow the `helm:review-pr-ticket` command.
2. Load `code-style` (plus its shared and language rules) BEFORE
   judging any style finding. The formatter owns formatting — never flag it.
3. Load `helm:refactor-with-guru` and its code-smell index
   for the code-smell dimension.

DO NOT POST ANYTHING TO GITHUB. Skip the review-posting step.
The feature or ticket below replaces Step 2 of the command: do not look it up again.
Write no Helm record (no `harness` write). Return your report as your final message.

Do NOT deep-review test files — a parallel agent owns them. Focus on production code,
migration safety, ticket alignment, and security correctness.

PR facts (do not refetch):
- repo <REPO_SLUG>, PR #<N>, <state>, base <baseRefName>
- title: <title>
- headRefOid: <HEAD_SHA>          <- read every file at this ref
- origin/main frozen at: <BASE>   <- read main's files at this ref
- author: <login>; ground truth: feature <FEATURE_ID> (module <module>), or ticket <TICKET> when no feature (fetch with the issue tracker's tool the workflow profile's Tools names)
- <N> files, +X/-Y. mergeable=<...>, mergeStateStatus=<...>
- main's newest migration: <name or id> and its ordering key

PRODUCTION FILES IN SCOPE:
<list>

WHAT THE PR CLAIMS TO DO:
<the author's own summary, condensed>

THE FEATURE'S ACCEPTANCE (from Step 1; for a ticket, its asks instead):
<the feature title, then each acceptance item as "AC-id: text">

Read files ONLY at an explicit ref:
  gh api "/repos/<REPO_SLUG>/contents/<path>?ref=<HEAD_SHA>" --jq '.content' | base64 -d
  git show "origin/main:<path>"
The local <REPO_ROOT> working tree can lag behind main — a grep against it can
produce a false finding. Do not use it for any claim in your report.

ANSWER THESE, verifying by reading code:
<3-6 questions aimed at this PR's specific risk — auth/token handling, fail-open
paths, migration safety, enforcement completeness, blast radius. Ask about the
mechanism, not just the outcome.>

Report in the skill's format: permalinks pinned to <HEAD_SHA>, highest severity
first, prose in the style the profile's Review output set, bold **Risk:**/**Fix:**,
header counts line, plus an overall verdict. End with one line
per acceptance item (pass / fail / not shown, with the file:line that decides it) when a
feature is given, then two explicit lists: what you VERIFIED by reading code, and what you
INFERRED without verifying. Last, the lanes table of Appendix C, one row each for goal,
architecture, correctness and conventions<, and design: only when Step 1 matched a UI path>,
scored on these scales (Appendix C, pasted):
<Appendix C>
```

### A.2 — Test quality

Same SETUP block, with `helm:review-pr-tests` as step 1, `helm:test-policy` and its profile loaded as step 4, and this scope and question set:

```
DO NOT POST ANYTHING TO GITHUB. Skip the posting step.
The feature or ticket below replaces Step 2 of the command: do not look it up again.
Write no Helm record (no `harness` write).

TEST FILES IN SCOPE:
<list>

THE FEATURE'S ACCEPTANCE (from Step 1; for a ticket, its asks instead):
<the feature title, then each acceptance item as "AC-id: text">

Judge every test with helm:test-policy; cite its section in each finding.

ANSWER THESE:
1. Deleted coverage. This PR removes <N> lines of test code. For each significant
   deletion: was it covering behavior that still exists? Net coverage must not drop
   for surviving behavior. Name any deleted assertion whose behavior is still live
   and now untested.
2. Would each new test fail if the production change were reverted (test-policy §4)?
   Trace it — does it cross the boundary it exists for (§1, §3.1)?
3. Do the tests build fixtures from the real shape (§3.2)? A fabricated fixture is
   how a live bug ships green.
4. For every guarantee the PR description promises, is there a test that would fail
   if the guarantee broke (§3.10)? List the promises with no test.
5. New security-critical code (token minting, auth, scope enforcement): does each
   rule have its unhappy path (§2) — tampered, expired, wrong audience, missing
   claim — or only the happy one?
6. For each acceptance item (when a feature is given): which named test would fail if
   it broke? Answer pass, fail or not shown, with the test path.
7. Which tests are in tiers the local test gate skips (test-policy's profile
   names the tiers and their commands)? Check whether CI ran them AT THE HEAD
   SHA — compare any CI summary comment's updated_at against the head commit
   date, and check `gh run list --branch <headRefName>`.

End with the lanes table of Appendix C, one row for tests, scored on these scales
(Appendix C, pasted):
<Appendix C>
```

## Appendix B — standing repository checks

Run these whenever the diff touches the migrations directory or a schema file. The profile's **Standing checks** add the failure modes this project's tools and deploy order make recurrent.

### B.1 Migration ordering

If the PR adds a migration, check it against the base branch's migration history before accepting it. It must not reuse a number or key the base branch already took, and it must order after the base branch's newest migration by whatever rule the migration tool applies. A tool that applies only migrations newer than the last applied one skips an older one with no error, so an ordering fault can be silent.

Where migrations run ahead of the application build, a destructive change (a dropped or retyped column) goes live while the old code still runs. Before calling that a blocker, check whether the base branch still reads the column, whether it is nullable, and whether the data is recoverable on rollback. When it bites, land the code first and the drop in a follow-up PR after the deploy is confirmed live.

## Appendix C — review lanes and their scales

Each lane gets a quality and a risk from 1 to 5, with one reason each. A.1 scores design only when Step 1 matched a UI path. The documents a lane reads come from the profile's **Project brief**.

| Lane | Pass | Question |
|---|---|---|
| goal | A.1 | Is the problem real; does the change match the acceptance and the documented decisions, with no duplicate work and no scope creep? |
| architecture | A.1 | Is each part where the project's structure puts it, with one responsibility, reused before built? |
| correctness | A.1 | Is it right on every path, failures and the project's sensitive areas first? |
| conventions | A.1 | Does it follow the Project brief and `code-style`, formatter-owned formatting excluded? |
| design | A.1 | Does it follow the design system the Project brief names? |
| tests | A.2 | Do the tests meet `helm:test-policy`? |

- quality: 5 merge as-is · 4 merge, only nits · 3 merge after small fixes · 2 do not merge, a real defect · 1 do not merge, wrong approach;
- risk: 1 no production effect · 2 fails loudly, trivially reverted · 3 visible bug in one flow · 4 quietly incorrect for a while, recoverable · 5 silent and irreversible.

Return the scores in exactly this table, one row per lane:

| Lane | Quality | Why | Risk | Why |
|---|---|---|---|---|
| correctness | 4 | one nit in the error text | 2 | a wrong path fails loudly |

Each cell is stripped of spaces and nothing else: a lane or score cell is bare (no backticks, no bold), a score is one whole number from 1 to 5, and a reason may hold any text but `|`.
