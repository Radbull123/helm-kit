---
name: pr-description
description: Use whenever Claude is about to create, open, or rewrite a GitHub PR — any phrasing ("create a PR", "open a draft PR", "ship this", "make a PR for these changes", "let's push this up", `/helm:pr-description`) — OR when the user asks to audit, clean up, fix, or rewrite an existing PR's description ("audit PR #123", "rewrite the PR description", "the PR body has bad references", "this PR description is too long", `/helm:pr-description review <pr-num>`). The skill OWNS the PR body — title, summary, the Helm feature and its acceptance when the work is one, root cause narration, commit table, test list, verification block, out-of-scope notes. It enforces an anti-pattern set (no local-only paths, no internal test labels, no text the project forbids such as a generation footer, no broken GitHub URLs) before any `gh pr create` or `gh pr edit` runs. Trigger this skill even if the user does not name it explicitly — any PR-creation or PR-rewrite intent qualifies.
category: development
runtime: local
---

# PR description writer

Codifies a PR-body style and prevents the recurring anti-patterns (local-only paths, internal test labels, broken GitHub URLs, and any text the project forbids, such as a generation footer) from shipping to GitHub. When the work is a Helm feature, the body names the feature and lists its acceptance items with where each is shown. It does not know your issue tracker, your repository's own body template or your workstation's scratch directories — your profile supplies those.

Two modes:

- **`write`** (default) — compose a new PR body and create the PR.
- **`review <pr-number-or-url>`** — audit and rewrite an existing PR's body.

The skill is the workflow. A separate Bash hook (configured via `/update-config`) is the safety net that intercepts `gh pr create/edit --body` invocations and blocks any body containing an anti-pattern; this skill ensures the body is right before it ever hits the hook.

## When to invoke

Any PR-creation or PR-rewrite intent. Some users frame it explicitly (`/helm:pr-description`, "open a draft PR"); some imply it ("ship this", "push this up", "let's open the PR"). Trigger on both.

For an *existing* PR, the cue is usually a PR number or URL plus an audit verb ("audit", "rewrite", "clean up", "fix the description on"). The skill should be invoked even if the user has already started by asking Claude to read the PR.

## Procedure — `write` mode

### 1 — Discover context

Run all of these and capture the output:

```bash
git rev-parse --abbrev-ref HEAD             # current branch
git log --oneline origin/main..HEAD         # commits to summarize
git diff --stat origin/main..HEAD           # net file change
git diff origin/main..HEAD --name-only      # the modified file list
```

Resolve the **base branch** carefully — `origin/main` is the default but some repos use `origin/master` or a different default. Confirm by running `git symbolic-ref refs/remotes/origin/HEAD --short 2>/dev/null` or `gh repo view --json defaultBranchRef --jq .defaultBranchRef.name`.

**Is the work a Helm feature?** Check this before looking for a ticket, because a feature id and a ticket key look alike. Scan the branch (`team-start` names it `<feature-id>-<slug>`, for example `PROJ-042-writers`), then the commit subjects, for `[A-Z]+-[0-9]{3}`. A match is a feature id only when its prefix is the `feature_prefix` of a module in the project's memory (`grep -l '"feature_prefix": "<PREFIX>"' <memory>/modules/*/roadmap.json`; `<memory>` is the memory folder at the project root; skip this check in a project with no `harness/` and no `.harness/`). If it is, read the feature, read-only:

- `<project>/harness/bin/harness status <module>` for its title.
- `modules/<module>/roadmap.json` for its `acceptance` items. A feature with none of its own is held to its iteration's `acceptance`.
- `harness brief <module> --topic <feature id>` for the brief, which names the feature's ticket when it has one.

A feature id is never fetched from the tracker. A key whose prefix no module owns is a ticket key.

**The ticket.** For a feature, it is the one its brief names, if any. Otherwise, if the branch name contains a ticket key (for example `ABC-123`), extract it via regex `[A-Z]+-[0-9]+` and fetch it with the issue tracker's tool.

> *Profile section **Tools** replaces this. It names the call that fetches a ticket and its related tickets, and the ticket's URL form; where it names none, use the tracker integration the session offers.*

Ask for the ticket's related tickets as well when the tool can return them — co-occurring tickets are valuable signal for the "Out of scope" section. If the tracker integration is unavailable or there is no ticket, ask the user once for the ticket ID (or proceed without one). A feature with no ticket in its brief needs none.

If the user passed `--ticket=ABC-NNN`, prefer that over branch-detected.

### 2 — Draft the body

Use this **exact** scaffold. Sections in this order; omit a section only if it would be empty for this PR type.

> *Profile section **Body** replaces this scaffold — a repository with its own pull-request template keeps it, and says so there. Steps 3 to 6 and the Key invariants apply to whatever body it names.*

```markdown
## Summary

<2–3 sentences naming what this fixes/adds in user terms. End with a
[ticket link](<ticket-url>) so reviewers
can click through. Skip the ticket link only if there is no ticket.>

## Feature

<Only when the work is a Helm feature; omit otherwise. Name it, then list
every acceptance item it carries, with where this PR shows each one.
The reviewer cannot open the project's memory, so write each item's
full text next to its id, never the id alone.>

`<FEATURE-ID>` — <feature title>

| Acceptance item | Where it is shown |
|---|---|
| `<AC-id>`: <the item's full text> | <`path/file.py:12-30`, a test path and name, or the verification step number> |

<An item this PR does not deliver gets "not in this PR" and the reason, or the
feature that does. Never leave a row blank.>

## Root cause

<Bug fixes only — skip for features and refactors. Narrate the failure
mechanism in 2–4 paragraphs. Reference real symbols and files in the diff
(`parse_range`, `ranges.ts:41-58`).
NEVER link to local docs — the diff itself is the citation.>

## What this changes

<One paragraph per major concern (e.g. "API", "Telemetry", "Schema").
Prose, not bullets. 2–4 sentences each. Tell the reviewer what shape
the diff takes and why each piece is there.>

## Commits

| | |
|---|---|
| `<short-sha>` | <conventional-commit subject> |

<One row per commit, pulled from `git log --oneline origin/main..HEAD`.
Net diff line: "Net diff: +X / −Y across N files." right after the table.>

## Tests

<Bullet list of new test files / what they cover. Name them by path.
This section says what was tested; which tests the change needed is
decided with `helm:test-policy`, and it lists only tests the diff contains.
If pre-existing tests fail on this branch, call them out and document the
`git stash` / re-run verification that confirms they also fail on stock main.>

## Verification before flipping to Ready for Review

<Numbered list of REAL reproduction steps — the exact command to run, the
exact input to give, the exact output or log line to look for. NEVER use internal
labels like A1/B1 — those resolve only via local docs the reviewer doesn't have.>

## Out of scope

<Bullet list of related-but-not-fixed items. Each entry is a ticket
link or a short prose explanation. Use this section to disarm questions the
reviewer would otherwise ask ("why didn't you also fix ABC-124?").>
```

### 3 — Run the anti-pattern grep

Before showing the draft to the user, grep it against the patterns in [`references/anti-patterns.md`](references/anti-patterns.md). If any match, **fix the draft** before continuing — don't ask the user to fix it. The whole point of this skill is that the body lands clean the first time.

The grep can be done inline in the skill (it's just regex), or by invoking the helper script:

```bash
python3 -I <skill-dir>/scripts/lint_pr_body.py < /tmp/pr-body.md
```

`<skill-dir>` is the folder holding this SKILL.md. The script returns non-zero on any match and prints offending line numbers. If invoked inline, log every match with its line + replacement before proceeding.

The script has built-in patterns for dead links, workstation paths and internal test-case labels, and reads the profile's **Local-only paths** section (`profile.md` beside this SKILL.md, or `--profile <path>`) for the project's local-only directories and forbidden text. It says so when no profile was read. It does not know the Helm checks in [`references/anti-patterns.md`](references/anti-patterns.md): check the draft for them by hand.

### 4 — Compute title

Conventional commits: `<type>(<scope>): <subject> (<TICKET>)`. For bug fixes: `fix(<scope>): …`; features: `feat(<scope>): …`; refactors: `refactor(<scope>): …`. For a Helm feature the id goes in the title where the ticket suffix would: `<type>(<scope>): <subject> (<FEATURE-ID>)`. Where the project follows `team-start`'s PR title `<feature-id>: <title>`, use that form instead. Pull the scope from the area the diff modifies (the package, module or app, for example `billing` or `web`). Where the project's Project brief names a commit or PR title format, that format wins. Cap subject at ~60 chars excluding the parenthetical ticket suffix.

### 5 — Present to user, then create

Show the user the full title + body. Ask one of:
- `--draft` (default): "Ship this as a draft PR?"
- `--ready`: "Ship this as Ready for Review?"

On approval, push and create:

```bash
git push -u origin <branch>
gh pr create --draft --title "<title>" --body "$(cat <<'EOF'
<body>
EOF
)"
```

Open as **draft** by default. An agent-opened PR is marked ready for review when a person says so, or when the lead's development workflow completes it (`helm:ai-development-workflow` §6). An agent merges one only where that workflow's Merge block and the project's profile allow it; by default it never does.

Return the PR URL to the user.

### 6 — Skip-push escape hatch

If the user passes `--no-push`, just print the title + body and stop. Useful when the user wants to copy-paste into the GitHub web UI or prep the body for an existing PR.

## Procedure — `review` mode

### 1 — Fetch the PR

The argument can be a number (`123`) or a URL (`https://github.com/<owner>/<repo>/pull/123`). Resolve both into `<owner>/<repo>` + `<number>` via `gh pr view` or by parsing the URL. Then:

```bash
gh pr view <number> --json body,title,url,headRefName --repo <owner>/<repo>
```

### 2 — Audit against anti-patterns

Run the same grep as the `write` mode (step 3). If the PR maps to a Helm feature (write mode, step 1), also check that the body has a **Feature** section naming it and that each acceptance item is written out with where it is shown; a missing or stale section is a gap to propose, not to rewrite silently. If zero matches and no gap, report:

> No anti-pattern issues found on PR #N. Body looks clean.

…and stop. Don't propose unsolicited stylistic rewrites — only fix what's mechanically wrong.

### 3 — Propose a rewrite for each violation

For every match:

1. Identify the surrounding paragraph/section (don't rewrite the whole body — surgical edits only).
2. Replace the local-only reference with **inlined content** that a reviewer can act on without the user's workstation:
   - Broken link into a scratch directory → inline the relevant fact (root cause, fix shape, verification step).
   - a workstation filesystem path → either remove or convert to a repo-relative reference.
   - Internal test-case label (`A1`, `B1`) → inline the actual reproduction steps.
   - text the profile forbids (for example a generation footer) → strip.
   - GitHub URL pointing at a path not in the repo → strip or rewrite.

### 4 — Show a unified diff

Render the proposed rewrite as a diff against the current body, scoped to changed sections only:

```diff
   ## Summary
-
-  Fix per [analysis doc](https://github.com/<owner>/<repo>/blob/branch/scratch/ABC-123/analysis.md).
+
+  Fixes [ABC-123](https://tracker.example.com/issue/ABC-123). The export job
+  silently skipped rows with a blank date, so monthly totals came out short.
```

Show this in the chat. Don't write it to disk.

### 5 — Ask for approval

Explicitly: "Apply this rewrite to PR #N?" — **never auto-apply.** The review mode is human-in-the-loop. If the user approves:

```bash
gh pr edit <number> --body "$(cat <<'EOF'
<rewritten body>
EOF
)" --repo <owner>/<repo>
```

If the user declines or asks for further changes, iterate on the diff.

## Key invariants

**Local-only directories that must never appear in a PR body.** The profile's **Local-only paths** section names this project's; the kinds are:

- the per-run scratch directory — analysis docs, plans, test cases. Workstation-only.
- the project's flow-document or notes directory, if it is not committed.
- agent worktrees. Workstation-only.
- agent configuration folders, where the project does not commit them. Personal.
- a local reports or drafts directory.
- the project's memory folder (the one `harness status` names) and the `.harness/` folder — Helm's records. Cite a feature by id and write its acceptance text out; never link or name a path into them.
- Any absolute or home-anchored path (built into the lint script).

> *Profile section **Local-only paths** adds to this list. It does not shorten it, and the lint script reads it.*

These directories *feel* like part of the repo because they sit inside the workspace, but they're not committed and any GitHub URL referencing them 404s.

**A generation footer or attribution trailer in a PR body is the project's rule.** The skill writes none. A project that forbids one lists it in **Local-only paths** as a `forbidden text:` rule, which the lint script then enforces; a footer that rule names is stripped unless the user asks for it in this conversation. Commit attribution belongs to the commit message, not to this skill.

**Internal test-case labels (`A1`, `B2`) come from a local test-case file the reviewer doesn't have.** Always inline the actual reproduction steps instead. The steps tell the reviewer exactly what to do; the labels tell them nothing without the author's workstation.

**Bullet labels in the Commits section (`abc1234`, etc.) are fine** — those are real short SHAs that exist in the repo's git history. They're not local-only.

> ***No profile switches off the built-in lint patterns or the test-case-label rule.*** A body with a dead link, a workstation path or an unresolvable label is wrong in every project. A profile adds rules; it does not remove these.

## Anti-pattern set

See [`references/anti-patterns.md`](references/anti-patterns.md) for the full regex list, examples, and proposed replacements. Read it whenever this skill triggers — both modes use it.

## Gold-standard reference

An invented example: a body whose Verification section said "passes the smoke set" and whose Summary linked a notes file in a local scratch folder. The cleaned version replaced "the smoke set" with the three commands it stood for, replaced the link with the one paragraph of facts the reviewer needed, and touched nothing else.

## Defaults

- **Draft by default.** Agent-opened PRs are `--draft`. Use `--ready` only on explicit user request.
- **No footer of its own.** The skill adds no generation footer or `Co-Authored-By` trailer to a PR body; it strips what the profile forbids.
- **Inline over link.** When in doubt about whether to link or inline content, inline. The cost of a paragraph of extra prose is much lower than the cost of a broken link.

## Why this skill exists

PR bodies kept shipping with local-only references — links into a scratch directory, internal test labels, broken URLs — and had to be rewritten. This skill enforces the rule on every PR Claude opens.

The pairing with the Bash hook (via `/update-config`) is intentional: the skill produces the right body the first time; the hook is the mechanical guardrail that catches any future regression. Either one alone leaves a gap.

<profile override_path="profile.md">
This skill states the defaults. That file, if it exists, inherits them and may replace any of
them. Read it before you act. Where it speaks about something this skill also covers, it wins.
Where it is silent, this skill still governs — a profile states differences, not a whole policy,
and an absent section is not an instruction to drop the default. If it names a path that is
missing, say so and use the default rather than guessing.
</profile>
