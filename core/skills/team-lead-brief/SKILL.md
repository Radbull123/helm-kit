---
name: team-lead-brief
description: Explain how code or a design question works to a reader who must decide about code they did not build — by default a technical lead who reads documentation, not code, and doesn't know what the previous author built. Use whenever the owner asks "how does X work", "I don't get it", "give me more context", "explain it with real code", "what do you mean by …", or before asking them to decide a design question they may not have the background for.
---

# Brief a new team lead

The reader by default: a technical lead who reads documentation rather than code and did not build what they are asked about.

> *Profile section **Values** replaces the reader (`audience`).*

**Inputs:** the question; the repo and a pinned `origin/main` SHA.

**Steps**

1. Read the code at the pinned SHA first. Never explain from memory or old notes.
2. **Data first.** Show a table of the data involved: where each piece lives (`file:line`, and the table, type or file that holds it), what it holds, and a tiny example value.
3. **The flow today.** Draw a Mermaid sequence diagram, then show a shortened real code snippet with `file:line`.
4. **The gap.** Show a table: "each way this can happen → what happens today".
5. **One concrete story.** Walk through it step by step to show how it fails (for example: the request times out → the client retries → the first request finishes after all → two rows).
6. **The change.** Give a before/after code sketch. Say what does **not** change.
7. **The decision.** Give a short options table (option / what happens / risk), a recommendation, and one direct question.
8. Define every term the first time it appears ("stale = the cached copy is older than its source").

**Output:** the explanation in chat. If the task reuses it, also put it in the task's doc and record it with `harness evidence … --bottom-line "<the verdict first, 1-3 sentences>"`, citing the SHA as `--artifact-rev`.

**Done when** the reader can answer the closing question without asking what a term means.

<profile override_path="profile.md">
This skill states the defaults. That file, if it exists, inherits them and may replace any of
them. Read it before you act. Where it speaks about something this skill also covers, it wins.
Where it is silent, this skill still governs.
</profile>
