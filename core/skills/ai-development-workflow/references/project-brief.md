# Project brief — pasted into every worker and reviewer prompt

> *Profile section **Project brief** fills this template. It replaces what each heading says the project writes and the heading's default lines, and adds to its standing lines; it cannot remove a standing line.*

The project brief is a digest of the project's own agent instructions, engineering guidelines, testing docs and pull-request template, as of the default branch on a date it states. This file is its template. Each project writes its brief in the profile, section **Project brief**, under the headings below. The orchestrator builds the brief heading by heading — this file's standing lines, then the profile's text for that heading — and pastes it into every worker and reviewer prompt, prepended with the run-specific lines (the feature's title, acceptance and brief, `BASE_SHA`, worktree, doc anchors chosen for the feature).

Under each heading, the **standing** lines hold in every project and are always pasted; the profile adds to them and cannot remove one. A **default** line is what applies when the profile says nothing about it; the profile's text for that heading replaces it. The *project writes* line says what the profile puts there. A heading the profile leaves out is pasted with its standing and default lines only. Do not paste the *project writes* lines into a brief.

## Where and how to read

Standing:

- Reference checkout `<REPO_ROOT>` may lag behind the default branch. Read code only at the pinned ref: `git -C <REPO_ROOT> show <BASE_SHA>:<path>`. Never grep its working tree for a claim.
- Read docs first, by anchor: the anchors the orchestrator adds for this ask. A long doc is opened at the section its anchor names, never whole.
- Repo-local skills auto-load when you work under `<REPO_ROOT>`. Let them trigger.

*The project writes:* the docs and anchors every run reads first; which docs are too large to open whole; the repo-local skills and what each one triggers on.

## Principles that become findings

Standing:

- Hygiene: no secrets in code, logs, commits or PR bodies; never approve a PR yourself.
- Size is a design signal: a change that is not a new feature, and that its task calls small, whose functional diff passes 300–500 lines (documentation and generated files excluded) is a finding — name the stage that took the wrong turn, or state in one sentence why the work is irreducibly that large.

*The project writes:* the engineering principles a reviewer turns into findings — its limits on function and file size, its naming and language conventions, any rule every change of a given kind must follow (for example, every public endpoint validates its input), where its docs live and when a change must update them, and whether formatting can ever be a finding. Also here: any hygiene rule beyond the standing one (for example, no customer data in logs or test fixtures), and the risks the PR reviewer's production-code pass checks first, beyond `<SENSITIVE_AREAS>` (for example authorization, input validation, backward compatibility of a public API).

## Tests

Standing:

- Which tests a change needs, at which layer, how many, what never to write and how a test is named: `helm:test-policy`, read with its profile. This heading says only how a run executes them.
- The worktree is committed and clean whenever a turn ends and whenever a run waits.

Default, until the profile's text for this heading replaces it:

- Run `<CHECK_CMD>` before a push. Otherwise run one file at a time: `<TEST_CMD> <path>`, which is also how a CI failure is reproduced. Nothing wider runs locally.
- Nothing is required before a commit beyond the test you are working on.

*The project writes:* the local test scope (whether a wider tier or the full suite may run locally, or CI owns the tiers, and which tiers CI runs); what, if anything, runs before a commit and before a push; a gate hook, if the project has one (any hook that refuses a push or the end of a turn until a check passes), and what it requires — the orchestrator then holds the worktree to that as well as to the standing line above; what a given kind of change must add in the same PR (for example, a new API endpoint brings a test of its contract). Where a test lives, how it is named, and how each layer runs belong in `helm:test-policy`'s profile (**Layers**, **Commands**, **Tests**), not here.

## Branch, worktree, commits

Standing:

- Worktree `<WORKTREE>`; branch `<BRANCH_PATTERN>` off `<BASE_SHA>`; the base is the project's default branch. Stage named paths only; never `git add -A` or `git add .`.

Default, until the profile's text for this heading replaces it:

- Commit subject: the project's own commit convention if its agent instructions state one; otherwise the feature id `<FEATURE>`, then a short imperative summary.
- No migration rule: the project's own docs say how a schema change ships.

*The project writes:* the commit subject's exact format (and so the PR title's and a refactor commit's); the migration rule, if the project has one; the install command a fresh worktree runs, and any other setup it needs before its tests can run.

## Draft PR

Standing:

- The PR stage opens a **draft** PR without asking, after `<CHECK_CMD>` and a push. Base is the project's default branch.
- No local machine paths in the body (home directories, scratch or worktree folders), no internal test-case labels. Lint before creating: `<PR_BODY_LINTER> < body.md`.
- Title in the commit subject's format (**Branch, worktree, commits**).
- The PR stays a draft while the lead works on it. At completion (SKILL.md §6: the PR reviewer approved and every acceptance item has `pass` evidence at the PR's head) the lead marks it ready for review. Merging follows SKILL.md §6's Merge block: by default the human merges.

*The project writes:* the body's exact shape and length (its pull-request template); whether the body carries a generated-by footer or an attribution line, and where one belongs instead; where notes too long for the body go, and where steps to take at merge go; where a ticket reference must appear and which check enforces it; any label a PR needs while still a draft.

## Review bot

Standing:

- Address every comment: fix it or reply why not.
- One push per round. Batch fixes.
- Treat each comment as a hypothesis: open the cited code, decide `REFUTED | PARTLY | CONFIRMED`, say which on the thread, ultrashort.

*The project writes:* the bot's account name and when it runs; the round budget, if the bot has one (how many rounds that request changes the project allows before a person is asked; with none stated there is no cap beyond `ROUND_CAP`); and what the bot expects of a push. A project with no review bot leaves this heading out, and the PR stage's bot steps have nothing to read.

## Review lanes

Standing:

- The PR reviewer scores the lanes of `helm:review-pr-full` Appendix C, quality and risk from 1 to 5 on its scales, and folds them with the lanes script (`stage-briefs.md` § PR — reviewer). The fold only makes the verdict stricter: `Approve.` still needs zero `P0` and `P1` lines.

*The project writes:* the UI paths (folder prefixes or globs) whose change makes the design lane apply, and the documents each lane reads (the architecture, the stack, the design system). A project that writes nothing has no UI path, so no design lane.

## Review output

Standing: none.

*The project writes:* how `helm:review-pr-full`, `helm:review-pr-tests` and `helm:review-pr-ticket` word what they produce — the sentence length and style, the severity vocabulary, whether praise is allowed, whether a footer is added, whether a review is posted as a pending review or at once — and whether a review may suggest running tests, or CI owns that. A project that writes nothing gets each command's own default.

## MCP

Standing:

- The tools the brief names come from MCP. `ToolSearch("select:<tool>")` before calling. If a tool does not appear, retry once after a short pause before concluding it is missing.

*The project writes:* how long a tool may take to appear, if a pause longer than a short one is needed; tool names belong in the profile's **Tools** section.
