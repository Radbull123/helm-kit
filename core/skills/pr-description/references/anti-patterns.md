# PR-body anti-patterns

The regex set below is what the `pr-description` skill greps every draft against before running `gh pr create` / `gh pr edit`. Any match blocks the create/edit and triggers a rewrite.

Read this file whenever the skill triggers — both `write` and `review` modes use it.

No profile switches off the built-in patterns (1-3, 6, and the home-path and `/Users/` prose patterns in `scripts/lint_pr_body.py`). A project's **Local-only paths** section adds to them: its directories become patterns 4 and 5 below and its `forbidden text:` rules become pattern 8, all loaded by the script from the profile. The script says so when it read no profile.

## Why these patterns

Each entry is a failure mode worth catching. Treat the list as living: when a new failure mode emerges, codify it here.

## The regex set

Each pattern has: a `name`, a Python-flavored regex, a one-line reason, and a concrete replacement strategy. Match against the body text **before** newline-escaping for shell.

### 1. Raw `/Users/` filesystem paths in markdown links

```regex
\]\(/Users/
```

**Reason:** A GitHub markdown link with a `/Users/...` href renders as a clickable link that 404s for anyone but the author. Pyright / VSCode also misrender these.

**Replacement:** drop the link entirely or convert to a repo-relative GitHub blob URL. If the linked content is workstation-only, inline what the reviewer needs to know.

### 2. `~/...` paths in markdown links

```regex
\]\(~/
```

**Reason:** Same as #1 — these are shell expansions, not URLs. GitHub doesn't expand `~`; the link is broken.

**Replacement:** same as #1.

### 3. `file://` URLs

```regex
\]\(file://
```

**Reason:** Local-only protocol. Renders as a blocked link in most browsers.

**Replacement:** strip or replace with the actual GitHub blob URL.

### 4. Local-only directory tree references in prose (from the profile)

Built from the directories in the profile's **Local-only paths**. With a profile that lists `scratch/` and `notes/`, the regex is:

```regex
(?<![A-Za-z0-9_/.])(?:scratch/|notes/)[A-Za-z0-9_/-]+
```

**Reason:** these directories *feel* like part of the repo because they sit beside it in the workspace, but the profile marks them agent-local and uncommitted. A project that commits one of them simply does not list it. Without a profile there is no pattern 4, and the draft is checked by hand against the kinds in the skill's Key invariants.

**Replacement:** inline the relevant content. If the original linked to `<scratch>/ABC-123/analysis.md`, write the root-cause analysis directly into the PR body. The PR description should be self-contained for a reviewer who has zero workstation access.

### 5. Broken GitHub URLs to local-only paths (from the profile)

```regex
github\.com/[^/\s)]+/[^/\s)]+/blob/[^/\s)]+/(?:scratch/|notes/)
```

**Reason:** GitHub URLs that point at `<owner>/<repo>/blob/<branch>/<local-only dir>/...` 404 because the directory is not in the repo. These come from naively constructing a "shareable link" from a local path.

**Replacement:** same as #4 — inline the content.

### 6. Internal test-case labels without inline definitions

```regex
\b(?:run|execute|reproduce|see)\s+[A-Z][0-9]+(?:\s*[/,]\s*[A-Z][0-9]+)*\b
```

**Reason:** a label like `A1` or `B2` comes from a local test-case file that the reviewer doesn't have. A reviewer can't act on "run A1" without the author's workstation. The pattern is a heuristic: a real name such as "S3" after one of those verbs also matches, and a person reads the match.

**Replacement:** inline the actual reproduction step. Instead of "run A1 to verify", write "call the export endpoint with an empty date range and confirm it returns 400."

### 7. Local paths inside fenced code blocks

```regex
(?ms)```[a-z]*\n[^`]*?(?:~/[A-Za-z0-9_.-]+/|/Users/)[^`]*?```
```

**Reason:** same as #1 and #2 but inside a fenced block. It catches the common case where the author wrote `cd ~/code/some-checkout && ...` in a code block, expecting reviewers to follow along. (The script's prose patterns already match such lines; this regex is for an inline check.)

**Replacement:** for command examples that reviewers would actually run, rewrite to be repo-root-relative (`cd packages/api && <test command>`). For commands that genuinely require the author's local setup (a worktree path, say), strip them — they don't belong in the PR.

### 8. Text the project forbids (from the profile)

Each `forbidden text:` rule in the profile's **Local-only paths** is a regex matched per line. A project that keeps generation footers out of PR bodies might list `🤖 Generated with \[?Claude Code\]?` and `^Co-Authored-By:\s*Claude`. The skill itself adds no footer and ships no such rule.

**Reason:** it is the project's own, and its profile gives it.

**Replacement:** strip the line. Leave the PR body ending cleanly at the last real section.

## Checked by hand

The lint script does not know these. Check every draft for them before showing it, in both modes. They are as binding as the set above.

### 9. A path or link into Helm's memory

A path under the project's memory folder or `.harness/` (for example `<memory>/modules/<module>/roadmap.json`), or a link to one. The memory is a separate repository the reviewer cannot open, so the link is as dead as a link into a scratch directory.

**Replacement:** name the feature by id and write the facts out in the body (see the **Feature** section of the scaffold).

### 10. An acceptance id with no text

A **Feature** table row, or prose, that cites `AC-…` and gives no text. The id resolves only in the memory the reviewer does not have, like an internal test-case label (#6).

**Replacement:** write the item's full text next to its id, and say where this PR shows it. An item the PR does not deliver says "not in this PR" and why.

## Replacement principles

When fixing a violation, always inline what the reviewer needs to act on. The PR body is read by people with zero access to the author's workstation; everything they need to evaluate the change must be in the body itself.

Don't be clever with cross-references ("see PR #N for context") unless that PR is genuinely the right place to look. Don't link to local-only docs hoping the reviewer will figure it out. Don't use shorthand that requires decoding.

The bar: a colleague who has never seen this branch should be able to (a) understand what's being changed and why, (b) run the verification steps themselves, and (c) make an approve/request-changes decision — all from the PR body alone.

## When to extend this list

Add a new entry whenever a PR body ships with a problem that:

1. Could have been caught by a regex.
2. Isn't already covered.
3. Has actually happened (not a speculative anti-pattern).

For each new entry: include the regex, the reason, an example of the failure mode, and the replacement strategy. Keep entries short and specific.
