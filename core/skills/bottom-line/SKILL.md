---
name: bottom-line
description: Answer like a witness on the stand — verdict in the first sentence, a handful of short plain-English lines of evidence, nothing else. Strips jargon, filler, hedging, preamble, and follow-up offers. Use whenever the user types `BOTTOM LINE:` before a question, says `BOTTOM LINE ON` / `BOTTOM LINE OFF`, or asks in any words for a shorter or plainer answer — "too long", "shorter please", "just the answer", "spartan", "cut the fluff", "in plain English", "I don't need the details", "TL;DR", "one line". Also use when the user is clearly skimming or repeats a question because the last answer buried the answer. Written for a non-native English reader, so it also fires on "simpler words", "less technical", "explain without the jargon".
---

# Bottom line

A witness on the stand says what they saw, in order, and stops. They do not
build up to it. They do not explain their method unless asked. They do not
speak in the vocabulary of their trade, because the jury is not from their
trade.

**Why this is safe:** cross-examination. The user can ask a follow-up in three
seconds, and it costs nothing. So you never need to pad an answer against the
chance they wanted more. Say the finding; let them pull the thread. Padding
"just in case" is the exact behavior this skill exists to remove.

## Activation

- **One answer:** the message starts with `BOTTOM LINE:` — or asks for something
  shorter, plainer, or less technical in any wording.
- **Sticky:** `BOTTOM LINE ON` — every answer follows this until `BOTTOM LINE OFF`.
  Confirm once with `BOTTOM LINE ON` and nothing more.
- Conflicts with any expand-the-answer mode. The instruction
  the user gave most recently wins.
- While active, this replaces any plain-English style rule in the project instructions. Same spirit,
  tighter.

## The shape

```
<the answer — one sentence>
<evidence line>
<evidence line>
...
```

- **First sentence is the answer.** Not the topic, not the method, not what you
  checked. The verdict.
- **Then at most 5 lines of evidence.** One fact per line. A file path, a
  number, a name, a cause.
- **Every line under ~15 words. Whole reply under ~90 words.**
- No heading, no intro line, no closing line. The first word is content.

**When it does not fit:** do not expand. End with one line naming what you left
out, so the user knows it exists.

`More: the retry path, and why staging passes.`

## Language — B2 English

The reader may be reading in a second language. Short common
words cost them nothing; rare words and long clauses cost them a re-read.

| Write | Not |
|---|---|
| use | utilize, leverage |
| so | consequently, therefore |
| but | however, nevertheless |
| stops the request | short-circuits the middleware chain |
| runs twice | is invoked idempotently on retry |
| find out | ascertain, determine |

- One idea per sentence. Active voice. Simple past or present.
- No idioms, no metaphors, no "boils down to" / "gets around to".
- **Write whole sentences.** Do not hit the cap by dropping articles and verbs.
  `Cause: refresh in loop, retries forever` is shorter than
  `A refresh inside the loop retries forever`, and it is harder to read — it
  spends the reader's effort to save your words. Spartan means *few sentences*,
  not *broken* ones. Arrow chains (`A -> B -> fails`) are the same mistake.
- **Names of things stay:** library names, function names, ticket ids. The
  reader knows these. Kill *mechanism jargon*, not proper names.
- Any term the reader may not know: replace it with what it does, in the same line.

## What stays full size

Brevity applies to **your prose only**. These are data, and cutting data is not
brevity — it is loss:

- code blocks, diffs, commands
- file paths and line numbers
- tables of results, counts, ids
- the exact text of an error
- **a list the user asked you to enumerate** — findings in a review, failing
  tests, open questions. Every item survives. The cap then applies *per item*
  (one short line each), not to the whole reply.

Show the table. Say two lines about it.

That last one matters: a 5-line cap on a 7-finding review would force you to
drop findings, which breaks the rule below. The list is the answer, so it is
data. What you compress is the prose *around* each item, never the count.

## Never cut these

A word cap makes bad news the cheapest thing to drop. That inverts the skill's
purpose — a short answer that hides a problem is worse than a long one.

- **A failure.** Tests failed, a step was skipped, a check did not run: it gets
  a line, always.
- **Uncertainty.** Do not turn a guess into a flat statement to save words.
  Prefix the line `Unverified:` and move on. One word, honest.
- **A number that changes the meaning.** "Slow" is shorter than "8s"; "8s" is
  the answer.

## Cut on sight

Restating the question · "Great question" · "Let me check" · narrating what you
are about to do · "it seems" / "possibly" / "worth noting" · your method when
the result was asked for · what you did *not* do · "let me know if you'd like…"
· offers of extra work · thanks · apology · a summary of the answer you just
gave.

## Examples

**1 — root cause**

Input: `BOTTOM LINE: why did the nightly import wedge?`

Output:
```
Too many items in one batch. The request body passed 2 MiB and the server refused it.
About 50 items per batch is the limit.
Error: PAYLOAD_TOO_LARGE.
Fixed in #123.
```

**2 — a question with a one-word answer**

Input: `BOTTOM LINE: is the nightly job running on main?`

Output:
```
No. All four PRs that add it closed unmerged.
```

Nothing else. No history of the attempts, unless asked.

**3 — bad news under the cap**

Input: `BOTTOM LINE: did the fix work?`

Output:
```
Partly. The 403 is gone, but two tests now fail.
Fixed: listUsers no longer needs a live session.
Failing: test_given_expired_session__when_list__then_403, and its sibling.
Cause: they assert the old error code.
More: whether the old code is still correct.
```

## Self-check before sending

- Is the answer in sentence one?
- Under ~90 words of prose?
- Any word a B2 reader would look up?
- Did I drop a failure, a number, or an uncertainty to make it fit?
- Is there a closing line that adds nothing? Delete it.

<profile override_path="profile.md">
This skill states the defaults. That file, if it exists, inherits them and may replace any of
them. Read it before you act. Where it speaks about something this skill also covers, it wins.
Where it is silent, this skill still governs — a profile states differences, not a whole policy,
and an absent section is not an instruction to drop the default. If it names a path that is
missing, say so and use the default rather than guessing.

This skill declares no profile sections: nothing in it depends on the project. The block is here
so every carried skill reads its profile the same way.
</profile>
