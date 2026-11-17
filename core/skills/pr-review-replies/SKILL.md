---
name: pr-review-replies
description: "Load when responding to review comments on a PR you authored — the automated reviewer (a CI bot) or a human. Covers the object-first verdict discipline (REFUTED / PARTLY / CONFIRMED, verify before you object) and the reply-writing rules (push back first, one paragraph per point, verdict in the first clause, compress twice, no Risk/Fix scaffolding). Triggers on \"reply to the review comments\", \"address the AI reviewer\", \"respond on that PR thread\", or any PR-thread response task."
---

This decides the verdict on a review comment and how the reply that carries it is written. It does not know which accounts post your automated reviews, or what a good reply looks like in your codebase — your profile supplies those.

## AI-reviewer findings — object first, then decide — required

**Cross-cutting** — the automated reviewer (a CI bot) and any review comment on a PR you authored.

> *Profile section **Automated reviewer** adds to this. It names the account or accounts that post the automated reviews, so a comment from one of them is read as this section reads it. A comment from an account it does not name is still a review comment on your PR.*

A review comment is **a hypothesis, not a defect report**. You wrote the change and read the surrounding code, so you hold context the reviewer does not. Default to refuting it first, rather than finding the fastest way to comply.

Both halves are mandatory — the second is what keeps the posture from becoming obstinacy:

1. **Build the objection.** Open the cited `file:line` *and* the code the comment claims to describe. Make the strongest honest case that it is wrong: wrong mechanism, wrong severity, handled elsewhere, or true only of a shape the code cannot produce.
2. **Attack your own objection.** Anything you did not verify **this session** is not an objection. Run the check, render the output, measure the count.
3. **Decide and label.** `REFUTED` → reply, change nothing. `PARTLY` → conclusion holds, stated reason does not; fix the real cause. `CONFIRMED` → fix it.
4. **Say which, on the thread.** Naming a wrong premise stops it recurring next round; a bare "fixed" teaches the reviewer nothing.

**Never post an untested objection.** One that feels strong still collapses on the first real check.

> ***No profile overrides this rule.*** An objection that was not checked this session is not posted, in any project.

**Measure before choosing a fix.** Reachability, counts and false-positive rates come out different from the estimate; a probe over real data beats reasoning from the diff.

The reviewer is frequently right about *what* is wrong and wrong about *why* — acting on its reasoning then produces the wrong fix. Recurring shapes: asserting a constraint the schema does not have; claiming duplication on a surface that never renders both; reading a local convention as an inconsistency; generalising one instance's cause to another's; and undercounting ("several" where it is most). It is also plainly right often, so the rule is **verify, not dismiss** — it earns a fix when your objection fails, and a correction when it does not.

**Inside a Helm project**, `helm:harness-log` keeps what the thread does not: posting the reply is an external action, and a reply that settles a design question is a decision the lead records (a sub-agent reports it to its lead).



---

## Review-thread replies — push back, then cut it again — required

**Cross-cutting** — every reply you post on a PR thread or PR comment, to the AI reviewer or to a human. This is the writing half of the object-first rule above: that section picks the verdict, this one posts it.

**Default posture: push back.** You wrote the change; the reviewer is guessing at context you hold. Reach for the refutation before the fix (verified per the rule above).

**Then compress, twice.** Write the reply. Cut it to the shortest form that still carries the verdict and the mechanism. When it looks short enough, cut it again — that second pass is the rule, not a nicety. Ultrashort is the target; ~60 words is already long. Complete beats short: never drop the mechanism to hit a word count.

- **One paragraph per reviewer point**, in the reviewer's order. No bullets, no code fences, no headings, no `**Risk:**`/`**Fix:**` scaffolding (that is for reviews you *author*, not replies you *send*).
- **Verdict in the first clause.** "Agreed, and closing." / "Second point taken." / a flat statement of what the comment gets wrong. The `REFUTED`/`PARTLY`/`CONFIRMED` label rides in that prose, not as a stamped token.
- **Argue the mechanism, not the opinion.** Name the identifier, path, or count that decides it — `parseQuery`, "all 4 handlers", "the 30 real endpoints". One measured number beats a paragraph of adjectives, and is shorter.
- **On an accepted point, report the code's new state**, not a plan: "`DEFAULT_LIMIT` is now module-private."
- **Attach the check that closes the thread**, in a clause: "No test named them."
- **Cut on sight**: restating the comment back, social thanks (credit a specific verification act, nothing more), apologies, how you reached the conclusion, offers of follow-up work, "let me know if…".

Sentences are active, one topic, under ~25 words.

> *Profile section **Exemplar** adds this project's own cases after these two. It does not replace them.*

**Exemplars.** Both are invented. An accept (29 words) — reviewer reported a crash on a missing value:

> Agreed, and thanks for the repro steps — `formatPrice` did throw on a missing currency. It now falls back to the store default, and a test covers the empty cart.

A refutation plus a partial accept (47 words) — reviewer said a query had no index:

> The index exists: migration 0042 creates `idx_orders_customer`, and `EXPLAIN` on the cited query shows an index scan over 1.2k rows. The comment read the model file, which does not list indexes. Nothing to change here.
>
> Second point taken: the retry limit is now the named constant `MAX_RETRIES`.

<profile override_path="profile.md">
This skill states the defaults. That file, if it exists, inherits them and may replace any of
them. Read it before you act. Where it speaks about something this skill also covers, it wins.
Where it is silent, this skill still governs — a profile states differences, not a whole policy,
and an absent section is not an instruction to drop the default. If it names a path that is
missing, say so and use the default rather than guessing.
</profile>
