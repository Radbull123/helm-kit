# Brief, human-readable comments

A comment exists to help the next reader of the code. If a comment reads like an AI explaining itself to a reviewer, or like a ticket-tracker entry, it's failing that job. The PR description is the place for design narration; git blame + the commit message is the durable trail for "why was this changed". The source file is for code and the minimum prose needed to make that code clear in isolation.

## Hard rules

> *Profile section **Comments** replaces the rules here on ticket references, length and docstring form where this project's convention differs, and names its ticket-key prefixes. It cannot touch the next section.*

- **No ticket references in source or docstrings.** No `ABC-123`, `XYZ-456`, `Closes #123`, `JIRA-XYZ`, `Regression for ABC-XXX:`. Tickets get closed, moved, deleted, or renumbered; the comment will outlive the ticket and lie. The PR description and commit message already carry the ticket — that's where it belongs.
- **Speak like a human, not like an AI narrating the diff.** Comments such as "Call the locale resolver first so the shared formatter picks up the user's region before the template step runs ..." or "If the cache lookup misses and no fallback is configured, hand the loader an empty dict — the renderer then ..." read like prose from the PR description. Drop the play-by-play of internal layer names, helper methods, and orchestration mechanics. Say *why we made this choice* in plain language; the code itself shows *how*.
- **Keep it short.** Aim for one line. Two short lines are fine when the explanation genuinely needs them — a long sentence that wraps, or two short sentences. If you find yourself writing a third line, that's a commit-message paragraph or a PR-description bullet, not a code comment.
- **Test docstrings encode behavior, not history.** No `Regression for ABC-123: ...`. What the test is called is `helm:test-policy`'s to decide; a one-line docstring restating the invariant in plain language is fine.

This composes with the self-check from Rule 2: a comment above a one-line guard that just narrates what the guard does → drop it. The names and the code carry it.

## A comment must be true

> ***No profile overrides this section.*** A false comment misleads every later reader, in any project.

A comment that misdescribes the code it sits above — names the wrong reason for a bound, claims a branch that doesn't fire, or describes a mechanism that was removed — is worse than no comment: it actively misleads the next reader and outlives the code it lied about. When you change code, update or delete the comment with it. If you don't actually know why a value or bound is what it is, don't invent a justification — state the honest reason or leave it unannotated. (Example: `# entries expire nightly, so the cache stays small` above a cache whose only bound is its `max_size=500` — nothing expires anything, and the comment sends the next reader looking for a job that does not exist.)

## What stays

- Short comments flagging a non-obvious constraint, footgun, or external invariant (`# The vendor API rejects page sizes above 100.`).
- `# TODO:` / `# FIXME:` markers (no ticket ID needed — git blame finds the author).
- Section dividers in long modules, if the codebase already uses them.
- Module-level docstrings explaining the file's purpose.
- Type annotations and named constants — these are not comments, they carry semantic weight.

## Worked example — the timeout floor

Three call sites build an HTTP client the same way.

```python
# ❌ Production code — 3-line AI narration with internal-mechanics play-by-play
# Round the timeout up through the settings loader before the session wrapper sees it,
# because the transport adapter's poll loop truncates a fraction to 0 and the wrapper
# then passes 0 on, which the client reads as "block forever".
timeout_seconds = max(MIN_TIMEOUT_SECONDS, math.ceil(settings.timeout_seconds))
```

The `max(...)` and the constant's name already say there is a floor. What the reader can't see is *why* there is one — say that in plain language, with no helper or layer names:

```python
# ✅ Same code, short human-readable WHY
# The HTTP client treats a zero timeout as "wait forever", so never send less than the floor.
timeout_seconds = max(MIN_TIMEOUT_SECONDS, math.ceil(settings.timeout_seconds))
```

Same story for test docstrings:

```python
# ❌ Ticket ref + multi-line narration
class TestTimeoutFloor:
    """Regression for ABC-123 / ABC-124: a fractional timeout must not reach the
    transport adapter as 0; the session wrapper is built with the rounded value."""
```

```python
# ✅ Same intent, plain language, no ticket
class TestTimeoutFloor:
    """A timeout under one second is sent as one second, never as zero."""
```

If the test's name already states the behavior (named per `helm:test-policy`, e.g. `test_timeout__when_under_one_second__then_sends_one_second`), drop the docstring entirely. The ticket lives in the commit message and the PR — never the source.
