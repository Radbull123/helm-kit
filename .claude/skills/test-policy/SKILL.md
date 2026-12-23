---
name: test-policy
description: Use when deciding which tests a piece of work needs, before writing them, or when judging whether a change has the right tests. Triggers on "what tests do I need", "unit or integration", "is this enough coverage", "should I mock this", "test naming", "too many tests", "no tests added". States which layer, how many, what never to write, and how to name them.
---

# Test policy

This decides **which tests a piece of work needs, and how many**, before any of them is written. It
does not decide how to run them, and it does not know your stack — your profile supplies that.

Read it when you are about to write tests, and when you are judging someone else's. The two are the
same question asked at different times.

---

## 1. Which test to write

> *Profile section **Layers** replaces this one. It names this project's layers and how to write each; the rule below is what stands when it is silent — and a list of layers that does not name the boundary you are crossing is silent about it. No boundary is left without a layer because a list was written before it existed.*

**Key on the boundary the change crosses, never on how hard the change looks.** Difficulty is a
judgement; a boundary is a fact you can check by reading the code.

1. **Does it cross a boundary you do not own** — another team's service, a vendor, a model, anything
   whose shape can change without your repository changing? → a test against **the real thing**.

   A contract you do not own drifts. A stand-in for it cannot drift — which is exactly why it keeps
   passing while production breaks.

2. **Does it cross a boundary you own** — storage, the file system, a subprocess, your own entry
   points? → a test against **the real one**, not a stand-in for it.

3. **Is it pure** — no I/O, no clock, no randomness, no process, no network? → the cheapest test is
   enough. Pure means pure: a function that reads the clock is not.

4. **Otherwise → the boundary test.** The default is the costlier layer, so the burden of proof is on
   choosing the cheaper one, never on choosing the thorough one.

**If you added a door, a test comes through the door.** A new entry point — a command, a route, a
public function others will call — needs a test that enters by it. Testing what sits behind it does
not catch a wrong signature, a missing dependency, or wiring that was never connected.

Two things follow. **A rule about how your code reaches out is not a rule about how a test comes in:**
a project that forbids faking the tools it calls has said nothing about entering its own command.
And **where the door opens only at a costly layer, the door's test is one of that layer's tests, not
an extra one** — send the case that proves the most through the door, instead of paying once for the
case and again for the door.

**Proving a thing was built is not proving it works.** A test that it compiles, parses, serialises or
renders asserts the shape of an artifact. Pair it with one that runs the artifact, or drop it.

Your profile names this project's layers and how to write each one.

---

## 2. How many is enough

> *Profile section **Budget** may add a ceiling. It cannot cut below the floor: one happy path and one unhappy path per rule.*

### What a behaviour is

Everything below counts behaviours, so this comes first.

**A behaviour is one rule you could state in a single sentence to someone who will never read the
code.** Three consequences, and they do all the work:

- **If stating it needs *and* or *or*, it is two rules.**
- **If stating it needs the name of a function, a branch, or a line, it is not a rule — it is
  implementation.** Implementation does not earn tests of its own. A branch is how a rule is built,
  not a thing the caller can want.
- **Several inputs that one sentence covers are one test over those inputs**, not one test each. Five
  rows of a decision table are one rule — *the first question that matches decides* — and one test
  carrying five cases.

**Write the sentences before you write the tests.** That list *is* the list of tests, and its length
is the number you have to defend. If it is longer than the description of the change itself, you are
testing how the code is built instead of what it does — go back and re-read it for *and*, for *or*,
and for the name of a function.

**Counting:** one test is one rule. A test carrying several cases is still one test, however many
rows it has. Say the case count next to it; never add the rows to the total to look thorough.

### The budget

**One happy path and one unhappy path per rule — that is the number, not a starting point.** More
tests come from stating more rules, never from writing more tests against one.

- **A rule with no unhappy path earns one test.** Where every input returns something valid and
  nothing can be refused, there is nothing to pair the happy path with. Do not manufacture a second
  test by splitting the rule along its branches.
- **A third test needs a different rule**, not a different number and not a different branch of the
  same sentence. Two values the same sentence covers are two cases of one test.
- **A regression test only for a bug actually observed**, and its name says what was observed. A
  regression test for a bug nobody has seen is a guess with a test's authority.
- **Write none at all** when the change has no observable behaviour: a rename, a comment, a
  reordering already covered by what exists.
- **Do not test what a library guarantees.** If an assertion could only fail when the library is
  broken, it belongs to that library's suite. Validation libraries, serialisers and type systems come
  with their own tests; yours restate them at your expense.

**Which one first:** the test that fails for the reason you believe the work is needed. If you cannot
write that test, you cannot yet state the problem, and more tests will not fix that.

### Which inputs go inside a test

The rules above set how many tests. These two set how many cases go in one, so the answer is derived
rather than felt.

**Equivalence partition — inputs the rule treats alike are one class, and one of them is enough.**
Split by what the program observably does: the same result, the same refusal, the same message is one
class, and a different message is a different class. A second case drawn from a class you already
cover buys nothing.

**Boundary value — where a class ends, take the case on each side of the edge.** Ordered things —
counts, sizes, rungs, thresholds, positions in an order — fail at the edge and nowhere else, so a case
from the middle of a class proves the least of any case you could pick.

Partition by what the rule promises, never by the branches the code happens to have today: the second
kind is implementation wearing a case's clothes, and it rots the moment a branch moves. And say the
cost out loud rather than pretending it away — a partition is a claim that those inputs are alike, so
on the day that stops being true, nothing here will notice.

**A shared function gets its full table once**, where the function itself is entered, **and one case
per caller** that proves the caller uses it; the table repeated at each caller is surplus.

The only test or case that would catch the loss of a protection (access, the owner's rights, data
loss) is never surplus, whatever class it is in.

---

## 3. What never to write

> *Profile section **Standing checks** adds to this list. It does not shorten it — these twelve hold in every project.*

1. **A stand-in for the boundary the test exists to exercise.** If the test is there because the code
   talks to storage, storage is not replaced. **This forbids the double in the test that is about the
   boundary, not every double:** a test about a rule sitting *above* a boundary may drive it through
   a seam the code already owns, on one condition — a test that crosses the real boundary exists.
   Without that one, the scripted test is the only evidence there is, and it cannot fail for the
   reason the real boundary fails.
2. **A local re-declaration of a type the real system owns.** A hand-written copy of a payload or
   record shape cannot drift when the real one does.
3. **A test that patches the system under test and then asserts a helper was called.** That proves
   wiring, not behaviour, and it passes when the helper does the wrong thing.
4. **A test that asserts the envelope and not the content** — a status, an exit code, "it did not
   raise" — with nothing about what was actually produced.
5. **A skip or an expected-failure whose reason names no record.** Prefer skipping: an
   expected-failure passes silently when the bug is in the test's own setup, so a group of them can
   hide one real defect for as long as nobody looks.
6. **A conversion that leaves both halves** — the replacement added, the thing it replaces still
   running.
7. **Waiting on elapsed time instead of on a condition.** A fixed pause is a guess that gets slower
   and flakier as it ages.
8. **Tests that share mutable state** and pass only in the order they happened to run.
9. **A test on the text of a document**, unless a documented process must fail because of it. Where a
   check on shipped wording is the thing that stops a bad release, it is a gate and it is earned.
   Everywhere else, asserting that words appear in a file is noise with the shape of coverage.
   **Text the program prints is not a document.** Output is behaviour: where the rule is that a
   refusal names the field and the fix, a test asserts that it names them. Assert what the message
   must carry, never the whole sentence — pinning the wording turns every rewrite into a failure.
10. **Claimed coverage the change does not contain.** If the description says nine and the change has
    seven, either write two or say which two are missing.
11. **A test of a data shape on its own** — a schema, an entity, a value object, a record. A shape is
    not a unit of work: it is exercised by the tests of the work that uses it, where a caller can
    actually see it. A rule of your own that lives on the shape — a normalisation, a refusal, a
    derived value — is asserted through a user of the shape, not beside it. A standalone test on a
    shape earns its place only if the rule is yours rather than the library's **and** no test of a
    user can reach it. Fail either question and you have written a second copy of a test you already
    have (§3.6).
12. **Real data in a test.** No real person's name, email, handle, home folder, account or machine
    name, no real organisation's, and nothing copied from a real record, transcript or log — not even
    the user's own, not even "just to reproduce the bug". A test travels further than the bug: into
    every clone, every CI log and every release that carries it. **Before a value goes into a test,
    ask whether it came from someone real.** If it did, invent one that exercises the same case — the
    same capital, the same double space, the same length — from made-up names (`anna`, `Anna Doe`),
    `example.com` addresses and made-up ids. What may stay real is what is not about anyone: a
    library's version, a format, a public standard the test is about. When you cannot tell whether a
    value is personal, treat it as personal.

**When you touch a file whose tests break these rules, fix them in the same change.** Not as a
separate task that will not happen.

---

## 4. Can this assertion actually fail?

> ***No profile overrides this section.*** It does not depend on the project, and a project that wants it gone wants to lie to itself.

**A test that passes whether or not the behaviour works is the most common defect in test code.** It
is worse than no test, because it reports that the question was asked.

Two shapes account for most of them:

- **The expected value is produced the same way the code under test produces it.** A bug in that
  computation is then present on both sides, and the comparison cannot see it.
- **A fixture matches today's implementation by accident.** It goes red only when something new is
  added — which this change is not adding.

A third is easy to miss: **a rendered or serialised form can be blind to what you meant to assert.**
A query builder that binds literals as parameters renders `id == 42` and `id == 1` identically, so
comparing the rendered text proves nothing about the value.

**The check, before you trust a new assertion:** swap the implementation for the wrong answer in your
head and confirm the test goes red. If it would still pass, compute the expected value independently
of the code under test — by hand, from the specification, from a known-good record — or delete it.

---

## 5. How to name it

> *Profile section **Tests** replaces this one — a project with an established convention keeps it, and says so there rather than ignoring this in silence.*

```
test_<what>__when_<condition>__then_<expected>
test_given_<setup>__when_<action>__then_<result>
```

The form is not decoration. **A name with no `when` usually means the test has no condition** and is
asserting a constant. **A name with no `then` usually means it asserts that nothing threw.** Writing
the name first makes both visible before the body hides them.

**One behaviour per test.** A name that needs *and* is two tests.

---

## When the test you need is impossible

Say so where the work is recorded, name what would make it possible, and leave the gap open.

**Do not substitute a cheaper test to satisfy "tests added".** A missing test that is written down is
a known gap. A stand-in put there to make the box tick is an unknown one, and it will be read as
coverage by everyone who comes later.

## What this skill does not decide

- How to run the tests, or what they are called in this project — profile sections **Layers** and **Commands**.
- What a good test here looks like to copy — profile section **Exemplar**.
- Coverage percentages. A number is not this policy; behaviours are.
- Whether the work itself is right. A test proves the code does what someone intended, never that
  the intention was correct.

<profile override_path="profile.md">
This skill states the defaults. That file, if it exists, inherits them and may replace any of
them. Read it before you act. Where it speaks about something this skill also covers, it wins.
Where it is silent, this skill still governs — a profile states differences, not a whole policy,
and an absent section is not an instruction to drop the default. If it names a path that is
missing, say so and use the default rather than guessing.
</profile>
