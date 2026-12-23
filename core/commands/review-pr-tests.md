---
name: Review PR Tests
description: Audit the tests in a pull request against helm:test-policy — meaningfulness, mock hygiene, infra reuse, and the project's testing conventions. Prioritizes findings P0-P4.
---

# /helm:review-pr-tests

> Project values (`<REPO_SLUG>`, `<TICKET_PREFIXES>`) come from the Values section of the profile of `helm:ai-development-workflow` — the file `profile.md` beside that skill's SKILL.md. Read it before you start. A value the profile does not give is asked of the user once, not guessed. `<TICKET_PREFIXES>` is read only by Step 2's ticket fallback, which still matches ticket keys.
>
> The command also runs standalone, for a person reviewing any PR. It finds a Helm feature when the project has one and writes no record itself.

Review the tests in a pull request and assess whether they meaningfully validate the changes. Focuses on test quality, not general code review. Output is a prioritized list of findings (P0-P4) — shown in chat with a For Helm block when the PR maps to a feature, then posted to GitHub as a pending review so you can hit "Finish your review" in the UI.

## Usage

```
/helm:review-pr-tests <pr-url-or-number>
```

**Examples:**
```
/helm:review-pr-tests https://github.com/<REPO_SLUG>/pull/123
/helm:review-pr-tests 123
/helm:review-pr-tests 123 --repo <REPO_SLUG>
```

If only a number is provided, default repo is `<REPO_SLUG>`.

## Scope

This command reviews **tests only** — not the production code being tested. For general code review, use `/review` or the `code-review:code-review` skill.

## Core Principle: Meaningful Tests Over Checkbox Tests

**Judge the tests with `helm:test-policy`.** It decides which tests a change needs, at which layer, how many, what never to write, whether an assertion can fail, and how a test is named; read it and its profile before the first finding. This command adds what the policy does not: the review procedure, the reading of mocks and fixtures in a diff, the severity scheme and the report.

Before every finding, also ask:

- **Does the assertion verify the right argument?** A bare "was called" check on a mock or spy, with no check of the arguments, is often worthless — the interesting bug is usually in the argument values.
- **Does the test data look real?** Arbitrary generated ids with no relationship to the scenario often mean the test can't detect wrong-entity bugs.
- **Is the test itself well-structured?** Test code is code: a new fixture / helper / test body is subject to the same refactoring.guru smell catalog as production code (eager test, long obscure setup, duplicated arrange-blocks, a god-helper). Validate new test code against the `helm:refactor-with-guru` shape — behavior-preserving, smallest move, YAGNI.

## Reference Conventions

First determine the PR's stack, then load the matching conventions. Items 1-3 apply to every stack.

1. **Code-style baseline (stack-aware)** — load `code-style` **before** writing any suggestion or judging stylistic findings on test code, and apply its rule file for the PR's language (`rules/<language>.md`) over the shared `rules/common/` (names encode role, human comments, magic numbers, named results). Where a formatter owns formatting, don't flag it. The don't-churn rule applies to test code too. If a parallel subagent is involved, pass this directive.
2. **Refactor-with-guru lens** — load `helm:refactor-with-guru` and its code-smell index before flagging structural test smells (Step 6 lens). That skill owns the code-smell / SOLID catalog; apply its shape to **test** code, behavior-preserving and don't-churn. Idiom check: its idiom reference for the PR's language (`references/<language>-idioms.md`). The production-code variant lives in `/helm:review-pr-ticket` (dimension 3f) — kept parallel.
3. **Test policy** — load `helm:test-policy` and its profile before judging any test. The project's runner, test-file naming, test naming, fixtures and session rules are that profile's sections **Layers**, **Commands** and **Tests**, and its **Standing checks** add to what a test must never do.

> *No section of the workflow profile changes this list. What a project's tests look like is `helm:test-policy`'s profile, so the developer who writes a test and this review that judges it read one source; the language's style rules are `code-style`'s profile.*

**Then, per stack:**
- **Naming**: judge it by test-policy's naming rule as its profile sets it — and don't flag the absence of another stack's idioms.
- **Mocks**: the runner's own primitives, asserted on their arguments. Reuse shared test-utils, fixtures and setup files over inline rebuilds.
- **Style**: the formatter plus the code-style rules for the language; where tests are already typed, "missing type annotation" is rarely a finding.

## Execution Workflow

### Step 1: Fetch the PR

```bash
gh pr view <pr_number> --repo <repo> --json state,isDraft,title,headRefOid,files
gh pr diff <pr_number> --repo <repo>
```

Verify:
- PR is OPEN and not a draft
- Capture `headRefOid` for file links in findings

### Step 2: Find the feature, else the ticket (subagent)

**Spawn a subagent** to do this step so the main context stays clean.

**2a. Find the feature, then read it.** Follow `/helm:review-pr-ticket` Step 2, sub-steps 2a and 2b: scan the branch name, the PR title and the PR body for a feature id (`[A-Z]+-[0-9]{3}` whose prefix a module in the project's memory owns), then read the feature's title and acceptance from that module's memory, read-only. A feature with no acceptance of its own is held to its iteration's. Skip this in a project with no Helm memory. The subagent returns the feature id, module, title and acceptance items.

**2b. No feature: find the ticket.** Scan the same three places for `<TICKET_PREFIXES>-\d+` (a key whose prefix no module owns is a ticket key, never a feature id). If no ticket ID is found either, note "No feature or ticket found" in the report header and skip the rest of Step 2. The meaningfulness assessment will rely solely on the PR description.

Fetch ticket details with the issue tracker's tool: id, title, state, description, priority and labels. Save the result to `/tmp/ticket-<TICKET_ID>.json` for use in Step 6. The same fetch applies to a ticket the feature's brief names: its comments can narrow the acceptance.

> *Profile section **Tools** replaces this. It names the call or command that fetches a ticket; where it names none, use the tracker integration the session offers.*

**2c. Extract the ground truth:**
- For a feature: its acceptance items, each as the behavior a test must be able to catch.
- For a ticket: the user-facing problem being fixed (what broke, for whom, under what conditions), the expected correct behavior after the fix, any edge cases or constraints in its description, and whether it is a bug fix, feature or refactor.

This becomes the **ground truth** for evaluating test meaningfulness in Step 6: a test is meaningful if it would have caught the failure the acceptance item (or the ticket) describes, or would prevent a regression of the fix. Wherever this command says "the ticket", read this ground truth.

Error handling (ticket fetch only):
- `401 Unauthorized` → check the tracker credentials the profile names; skip ticket fetch, note in report
- `404 Not Found` → wrong ticket ID; note in report
- Timeout → skip, note in report

### Step 3: Identify the changes being tested

For each non-test file changed in the PR, note:
- What behavior was added / changed / removed
- What the "contract" of that change is — what inputs produce what outputs

Cross-reference with the ground truth from Step 2: does the code change address what the acceptance (or the ticket) describes?

This is the reference the tests must actually cover.

### Step 4: Identify the test files

Any test file: the files test-policy's profile names as tests, else the PR stack's usual test-file pattern.

For each test file:
- Fetch the **full** file content at `headRefOid`, not just the diff, so context is clear
- Identify new tests, modified tests, and new fixtures

### Step 5: Load existing test infrastructure

Before flagging a "new fixture / helper" as duplicated, read what already exists — fetch with `gh api /repos/<repo>/contents/<path>?ref=<sha>` (base64-decode):
- The suite's shared fixture files — the closest one in the tree above the test file, and any nearby fixtures directory.
- The runner's setup and shared test infrastructure — setup and config files, shared test-utils and factories, and any per-package setup. This is the fixture-equivalent for the reuse check.
- The project's own testing skills, where it has them, and the test test-policy's profile names as its **Exemplar**.

### Step 6: Evaluate each new or modified test

For every new/modified test, first ask: **"Would this test have caught the failure the ground truth (Step 2) describes?"** If yes, it's meaningful. If not, explain why. For a feature, also note which acceptance item each test would catch; Step 8's For Helm block needs it.

For every new/modified test, answer:

**Alignment with the ticket or acceptance**
- Does the test scenario match the real-world conditions described in the acceptance item or ticket (account state, data shape, sequence of events)?
- Would the test have failed on the buggy code before the fix?
- Would the test still pass if someone reverted only the production change while keeping the test?

**Alignment with code change**
- Does this test exercise the code path that was actually changed in the PR?
- If the PR adds a rule — a behaviour, as `helm:test-policy` §2 defines one, not a branch — is that rule covered?
- If the PR changes argument semantics, do the assertions check the new semantics?

**Against `helm:test-policy`** — judge each test, and the PR's set of tests, by the policy's sections; cite the section in the finding.
- **Layer (§1)** — is each test at the layer the boundary it crosses demands, and does a new entry point have its test?
- **Budget (§2)** — too few and too many are both findings.
- **Never write (§3)** — its list, plus the profile's **Standing checks**. In a test file the PR touches, these are findings even where they predate the PR: the policy fixes them in the same change.
- **Can it fail (§4)** — run its check on every new assertion.
- **Name (§5)** — as the profile's **Tests** section sets it.

**Mock hygiene**
- Is every mock one the policy allows (§1, §3.1)?
- Do mocks return data that resembles real-world values (correct types, realistic cardinalities, plausible IDs)?
- Is there a mock patching a dependency that's already mocked in a shared fixture? (duplication)
- Are there mocks that only exist to make the test not crash, with no behavior verification?

**Assertion strength** — what test-policy §3.4 and §4 look like in a diff
- A "was called" check without the arguments → weak unless the call-happened-at-all is the interesting property
- An assertion comparing a mock's property with itself → tautological
- Checking only the type of a result without checking its value → usually worthless
- Missing assertions on the most interesting output of the changed code

**Infra reuse**
- Is a new fixture added that duplicates a shared one?
- Is test data re-built inline when a factory exists?
- Is a new helper defined that shadows an existing utility?

**Structural quality (refactor-with-guru lens)**

Test code is code — load `helm:refactor-with-guru` and its code-smell index and judge new test bodies, fixtures, and helpers against the same smell catalog. Apply its shape: diagnose in fundamentals, name the refactoring.guru smell, propose the **smallest behavior-preserving** move.
- **Eager test** — one test exercising several distinct behaviors (low cohesion; test-policy §5, one behaviour per test). Split into focused cases named by test-policy's naming rule.
- **Long / obscure setup** — a Long Method arrange-block that wants extraction into a fixture or a small builder.
- **Duplicated arrange-blocks** across tests → a shared fixture (this is the Duplicate Code smell on tests; if the duplicate is a shared fixture, report it under **Infra reuse**, not here — don't double-count).
- **God-helper** — a test helper doing too many things; SRP applies to test utilities too.
- **YAGNI guardrail** — don't demand a fixture abstraction for two call sites, or a base test class for a single subclass; over-structured test infra is itself a smell.
- **Don't-churn** — flag only smells **this PR introduces**, never pre-existing ones in untouched test code. In a test file the PR touches, test-policy §3 items are flagged even when they predate it (see above).

**Conventions** (apply the stack's set — see Reference Conventions)
- test-policy's profile (**Layers**, **Tests**, **Standing checks**) for naming, fixtures and the session-handling rule; type annotations on test arguments where the language convention asks for them; no docstrings when the name is self-describing.
- Mocks asserted on their arguments; formatter-owned formatting isn't a finding; another stack's fixture and session conventions do not apply.

### Step 7: Assign priority to each finding

| Priority | Meaning | Example findings |
|----------|---------|------------------|
| **P0** | Critical — test does not actually cover the change, or gives a false sense of safety | Test asserts on a path the PR didn't change; a rule the PR adds has no test; test passes for the wrong reason (mock returns whatever production asks for); test references a function that no longer exists |
| **P1** | Major — test would pass even if production were broken, or uses data that cannot occur in production, or repeats what another test already proves | Over-mocking such that the test only verifies the mock contract; mock returns an object shape that differs from the real one; a bare "was called" check where the argument is the whole point of the change; hard-coded input that the production code would never receive; a case of a class already covered, or a shared function's whole table repeated at each caller, unless it alone guards a protection (§2) |
| **P2** | Medium — test works but is poorly constructed | Duplicated mock when a shared fixture exists; multi-step mock setup that could be one fixture call; unused parameters in the test signature; fixture defined at class level that belongs in the shared fixtures for reuse; other tests beyond test-policy's budget (§2) |
| **P3** | Minor — style and maintainability | Naming doesn't follow test-policy's naming rule as the profile sets it; inconsistent with neighboring tests |
| **P4** | Trivial — cosmetics | Missing type annotations where the language convention asks for them; typos in variable names; unnecessary docstrings duplicating the test name; import ordering |

When two priorities could apply, pick the higher one (P0 > P1 > ...). If a finding crosses categories (e.g., wrong assertion + missing types), split it into separate findings so each gets its proper priority.

### Step 8: Write the report

Structure output as follows. Keep it tight — no emojis, no fluff, link every finding to the exact lines.

**Every finding title must follow this template exactly** — **no priority prefix in the heading**; priority is internal, surfaced only via the header counts and ordering:

```
### <gh_pr_related_lines_link> <short title about the issue>
```

Where:
- `<gh_pr_related_lines_link>` is a Markdown link pointing to the exact lines at `headRefOid`: `[file.py:L12-L18](https://github.com/<owner>/<repo>/blob/<headRefOid>/<path>#L12-L18)`
- `<short title about the issue>` is a concise description (≤ 80 chars, no trailing punctuation)

Example title:
```
### [refund.test.ts:L72-L79](https://github.com/<REPO_SLUG>/blob/<headRefOid>/src/billing/refund.test.ts#L72-L79) Partial-refund test repeats the full-refund test with a weaker assertion
```

Findings are written **human-readable** — the plain-English "explain it simply" version, not the dense rubric paragraph. Use short bold **Risk:** / **Fix:** mini-labels for the punchline; keep a `Suggestion` / code block **only when it concretely helps**. A light `NIT:` tag is fine for trivial ones.

> *Profile section **Project brief**, heading **Review output** (the workflow profile's), sets how findings are written and posted: the writing style, whether `P0`–`P4` appear in a finding's text, whether praise is allowed, any footer, and whether a review is left pending or submitted. Without it: plain English, problem first, active voice, short sentences; priority drives ordering and the header counts and stays out of finding titles and bodies; no praise or thanks; no footer; a review is left pending, never submitted.*

Full report structure:

```
## PR Test Review: #<pr_number> <title>

Feature: <feature-id> — <title> (module <module>)    [or: Ticket: <id> — <title>, or: Feature and ticket: none found]
Reviewed N test file(s). Found X findings (P0: a, P1: b, P2: c, P3: d, P4: e).

---

### <link> <short title>

<Plain-English what's wrong, 1-2 sentences — everyday terms, no internal jargon.>

**Risk:** <what real bug slips through if this ships as-is — one line.>
**Fix:** <the concrete change — one line.>

<Optional suggestion — only when a snippet concretely helps:>
```<language>
// illustrative fix
```

---

### <link> <short title>
...
```

Link format rules:
- Must use full `headRefOid` SHA, never `main` or a branch name
- Must include at least 1 line of context before and after the cited range (e.g. if the issue is on L14, link L13-L15)
- Use relative filename as link text (`test_foo.py:L12-L18`), not the full path — keeps titles readable
- Repo name in URL must match the PR's repo

Order findings from highest priority to lowest. Within a priority, order by file, then by line number.

If no findings above P3, state that explicitly and summarize what was checked.

**The For Helm block.** When Step 2 found a feature, end the report with this block. The command never runs `harness` itself: the lead turns the block into evidence on the feature. Leave it out when no feature was found.

```
### For Helm
Feature: <feature-id> (module <module>) · reviewed at <headRefOid> · <pr_url>

| Acceptance item | Result | Decided by |
|---|---|---|
| <AC-id: text> | pass / fail / inconclusive | <test path and name, or why none> |
```

Each row is one `harness evidence <module> --feature <feature-id> --criterion "<AC-id>: covered by a test that can fail" --checker "review-pr-tests" --artifact-rev <headRefOid> --result <result> --ref <pr_url> --bottom-line "<the verdict first, 1-3 sentences>"`. `pass` needs a named test that crosses the right boundary and fails if the behavior breaks (test-policy §4). `fail` needs a P0 or P1 finding against the item. An item no test touches, or one the PR leaves to a later change, is `inconclusive`, never `pass`. Status of the feature is not in the block: setting it is the lead's.

### Step 9: Post as a pending GitHub review

After the chat report is complete, post all findings to GitHub as a **pending review** so the user can hit "Finish your review" in the UI to choose COMMENT / REQUEST_CHANGES and submit. Skip this step when the user asked for chat only, or when **Review output** says reports stay in chat.

**9a. Create the pending review** (no `event` parameter = stays pending):

These are the GitHub MCP server's tools, under whatever server prefix this session exposes them.

```
pull_request_review_write
  method: "create"
  owner: {repo_owner}
  repo: {repo_name}
  pullNumber: {pr_number}
  commitID: {headRefOid}
```

**9b. Add one comment per finding, spanning the full cited line range** using `add_comment_to_pending_review`.

Each comment must highlight the entire block of lines from the finding (e.g. a finding on L5-L25 anchors to the full L5–L25 range, not just L25). This makes GitHub highlight the relevant lines as a blue bar in the diff view.

For each finding:
- `path` — relative file path from repo root (e.g. `src/billing/refund.test.ts`)
- `startLine` — first line of the cited range (always required, even for single-line findings — use the same value as `line`)
- `line` — last line of the cited range
- `side: "RIGHT"` — always RIGHT (new file state)
- `startSide: "RIGHT"` — always RIGHT
- `subjectType: "LINE"`
- `body` — the finding reshaped **human-readable**, formatted as:

```markdown
**<short title>**

<Plain-English what's wrong, 1-2 sentences — everyday terms, no internal jargon.>

**Risk:** <what real bug slips through if this ships as-is — one line.>
**Fix:** <the concrete change — one line.>

<optional suggestion — only when a snippet concretely helps:>
```<language>
<code example if applicable>
```
```

Body rules:
- Follow **Review output** for priority labels, praise and any footer (defaults above). A light `NIT:` prefix on the title is fine for trivial items.
- Keep it brief and jargon-free; the `Suggestion` block is optional — drop it on simple points.

**9c. Skip findings without a file anchor** — any report-level note that can't be tied to a specific file + line (e.g. "no tests exist at all") should be included in the top-level review body when calling `submit_pending`, not as a line comment. Since we leave the review pending, omit these unanchored notes from the pending review entirely.

**9d. Leave the review pending** — do NOT call `submit_pending`, unless **Review output** says otherwise. The user will submit manually via the GitHub UI.

After posting all comments, tell the user:
> Review posted as pending — open the PR's **Files changed** tab and hit **Finish your review** to submit.

## Output Constraints

- **Suggestions are code-level fixes.** Where the profile's **Project brief**, heading **Tests**, says CI owns the test tiers, never suggest running them locally.
- **Write no Helm record.** The memory is read-only here: no `harness` write, no edit under the memory folder. The For Helm block stays in chat; it is not posted to GitHub.
- **Don't re-review the production code.** If production looks wrong in a way that makes the test also wrong, note it once in the relevant finding; don't expand into a general code review.
- **Cite before claiming.** Every finding must reference a specific line range. Every convention violation must cite which rule and where it comes from (a `helm:test-policy` section, its profile, or `code-style`).
- **Skip nitpicks the author likely knows about.** If a typo is obviously an in-flight fix or a linter will catch it, don't surface it.

## Anti-patterns to Call Out Specifically

These show up often in tests and should be flagged when spotted. Items 1-8 are written without a language: in the PR's language, read them through its own mocking and fixture primitives — a spy asserted with its arguments vs a bare "was called" check, a stubbed return shape that doesn't match the real type, a fake clock unread by any assertion, and a stand-in for the boundary the test exists to exercise (test-policy §3.1).

> *Profile section **Standing checks** of `helm:test-policy`'s profile adds the project's language-specific spellings of these, for example its mocking library's idioms.*

1. **Two-step stubbing of a constructor** — disabling an object's setup just to prevent a crash, then overwriting its state by hand. Cleaner to substitute the dependency at the seam where the code under test receives it.
2. **Shared-state setup that runs for every test with no matching teardown**, breaking test isolation across runs (test-policy §3.8).
3. **Stubs whose properties are themselves stubs** — the production code reads `stub.child.status` and the test passes, but it tells you nothing about whether the real object has `child` at all.
4. **Assertions on call arguments by position when production may pass them by name** (or the reverse) — breaks when the call style changes and the behavior does not.
5. **Duplicate tests where one asserts the arguments strictly and the other only that a call happened** — the loose one adds no coverage over the strict one.
6. **Arbitrary generated ids with no entity relationship** — the test cannot detect "used the wrong entity's ID" bugs.
7. **Loading fixture files without asserting on any field only that fixture has** — the test still passes if the fixture is swapped for a different one.
8. **A faked clock value that no assertion checks** — the test silently depends on the order of clock reads.
9. **Eager test** (`helm:refactor-with-guru` lens; test-policy §5) — one test method asserting on several unrelated behaviors; when it fails you can't tell which behavior broke. Split into focused cases. P3 (P2 if it hides a real coverage gap).
10. **Long obscure setup or duplicated arrange-blocks across tests** (`helm:refactor-with-guru` lens) — a smell that wants extraction into a fixture / builder. P3; propose the smallest move, and route duplication of a shared fixture to **Infra reuse** above rather than reporting twice. YAGNI: don't demand the abstraction for only two tests.

## Related

- `/review` — full PR code review (not just tests)
- `/helm:review-pr-ticket` — owns the feature-then-ticket lookup this command's Step 2 follows.
- `helm:harness-log` — how the lead records the For Helm block as evidence.
- `helm:test-policy` — decides which tests a change needs, at which layer, how many, what never to write, whether an assertion can fail, and how a test is named. Every test-quality finding here is judged against it; its profile holds the project's runner, naming and fixtures.
- `code-style` — the stack-aware write-time baseline for style findings/suggestions on test code (its rule file for the PR's language over the shared rules).
- `helm:refactor-with-guru` — owns the code-smell / SOLID catalog (every GoF pattern has a leaf; a per-language idiom reference for the idiom check) the Step 6 structural-quality lens applies to test code; load it (and `references/index.md`) when running that lens.
- **Project testing conventions:** `helm:test-policy`'s profile, and the project's own testing skills.
