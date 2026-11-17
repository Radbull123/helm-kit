---
name: refactor-with-guru
description: >-
  Refactor existing code — a PoC, a shipped feature, or a technical design — using the
  refactoring.guru catalog (code smells, refactoring techniques, GoF design patterns) under an
  OOP/SOLID-first lens, behavior-preserving and test-gated. Use this whenever the user wants to
  refactor, clean up, restructure, untangle, simplify, de-duplicate, reduce coupling, or make code
  more extensible/maintainable; when code "feels" over-engineered or under-structured; when applying
  or evaluating a design pattern (Strategy, Adapter, Factory, Observer, etc.); or when polishing /
  hardening a technical design before or after implementation. Trigger even if the user doesn't say
  the word "refactor" or name a pattern — e.g. "this class is doing too much", "is there a cleaner
  way to write this", "this if/elif chain is getting out of hand", "make this easier to test",
  "split this god function". Do NOT use for greenfield feature design from scratch (brainstorm first)
  or for pure bug-fixing where behavior must change.
---

# Refactor with Guru

Improve the **structure** of existing code or a design **without changing what it does**, using
[refactoring.guru](https://refactoring.guru) as the golden-standard catalog. It does not know your
stack or where its working plan goes — your profile supplies that — and it does not decide which
tests form the safety net: `helm:test-policy` does.

Three things make this skill trustworthy rather than a pattern-cannon:

1. **OOP/SOLID is the diagnosis; patterns are the prescription.** You reason in fundamentals first —
   responsibilities, cohesion, coupling, the specific SOLID violation — and reach for a named pattern
   only when a fundamental clearly demands it. A pattern applied without a diagnosis is how code gets
   *worse* while looking more "designed". This is also what refactoring.guru's own
   [*Why learn patterns*](https://refactoring.guru/design-patterns/why-learn-patterns) and
   [*Criticism of patterns*](https://refactoring.guru/design-patterns/criticism) pages argue.
2. **Behavior is preserved, and you prove it.** Refactoring *means* "same behavior, better structure".
   The only evidence that behavior was preserved is a green test suite before and after. No structural
   change to untested code without a characterization test pinning the current behavior first.
3. **Smaller than you think.** One refactoring at a time, re-verify between. You are not rewriting;
   you are making a sequence of tiny safe moves.

This skill is mostly a **process** (below) that points into a **catalog** (`references/`). Read the
spine, then load only the catalog leaf the diagnosis sends you to. **`references/index.md` is the
roadmap** — the full catalog of code smells, refactoring techniques, and all 22 GoF design patterns
(Creational / Structural / Behavioral) by name + canonical URL. Every GoF **pattern** now has a
**`references/patterns/<name>.md` leaf** (intent, the lighter-idiom collapse, a before→after shown in
TypeScript with a Python note, relations, YAGNI) — read the leaf first when the diagnosis points at a
pattern. **Code smells and refactoring techniques have no leaves** — for those, the roadmap +
refactoring.guru is the source. And for the deepest detail — full write-ups, trade-offs, another
language — refactoring.guru is still the live source; fetch it with `WebFetch` when a case needs it
(recursing into nested catalog pages up to ~5 levels is fine). Never paste the site's prose or code
examples into our files; the leaves hold *our own* summaries and *our own* illustrative examples.

## The loop

Work through these in order. Each step names its completion criterion — don't advance until it's met.

### 1. Intake — classify the target, set the knobs

Decide which of three targets you're refactoring, because it sets the safety net and the deliverable:

| Target | Safety net | Deliverable |
|--------|-----------|-------------|
| **PoC / prototype** (usually untested) | Write **characterization tests** first (pin current behavior), *then* refactor | Edited code + refactoring plan |
| **Shipped feature** (has a suite) | Existing suite must be green before, re-run after each move | Edited code + refactoring plan |
| **Tech design** (a doc/interface sketch, no code yet) | No tests — instead capture the **invariants/contract** that must not change + an ADR | Revised design + ADR |

Capture the work's **id** — inside a Helm project the feature id (`<PREFIX>-nnn`), else a ticket id if
there is one (e.g. `PROJ-123`). If there's none, derive a
short kebab **slug** from the work. You'll write the plan to
`<RUN_DIR>/<work_id | slug>/refactoring-plan-<short>.md` — never block waiting for an id; fall back to
the slug and tell the user the path.

**Which stack?** Pick the target's language and use the matching idiom guidance (TypeScript and Python
have one each: `references/typescript-idioms.md`, `references/pythonic-idioms.md`; for another language,
apply the same question — class-based form or the language's lighter idiom — from its own conventions).
When the repository documents how a change ships (a contribution guide, a PR flow), honor it for
how the resulting change ships; this skill's `<RUN_DIR>/` plan stays out of the PR either way.

> *Profile section **Stack** replaces this paragraph. It names the project's languages, which one is the
> default target (and so which idiom file step 3 reads first), what its backend is built on, any
> language-specific gate a move must pass, and how a change there ships. The test runner and the
> linter are not part of it — `helm:test-policy`'s and `helm:code-style`'s profiles name those.*

**Is this really a re-architecture, not a refactor?** If fixing the code means *reconceiving its object
model* — you can't name the fix as a sequence of catalog moves, you need a whole new structure to migrate
toward — then the target design is an OOD problem, not a refactoring one. Route to the
`helm:object-oriented-design` skill first: it designs the target model (capturing current behavior as invariants
so the redesign stays behavior-honest), then hands back *here* to execute the migration as incremental,
test-gated moves. This skill stays trustworthy precisely because it makes small safe moves against a known
target — it is not the place to invent that target from scratch.

*Completion:* target classified, safety-net + deliverable knobs set, output path chosen.

### 2. Diagnose — OOP/SOLID first, smells second, patterns last

Read the code. Before naming any fix, name the **problem** in fundamentals:

- What are the responsibilities here, and is each unit doing one thing (cohesion) or many?
- What is coupled to what, and is that coupling necessary?
- Which **SOLID** principle is actually violated, and where? (Fast lens: `references/oop-foundations.md`;
  deep chapter with worked violation→fix examples in idiomatic TypeScript, plus a Python note:
  `references/solid.md`.)
- Which **code smell** does this present as? (See `references/index.md` Part 1 — the five families:
  Bloaters, OO-Abusers, Change-Preventers, Dispensables, Couplers.)

Write the diagnosis down in the plan. If you cannot name a fundamental problem, **stop** — there may be
nothing to refactor, and inventing structure is over-engineering.

*Completion:* the diagnosis names a concrete smell and/or SOLID violation, with file:line evidence.

### 3. Route — diagnosis → candidate fix, then challenge it

Open **`references/index.md`** — the **roadmap** of the full catalog and the diagnosis → fix router.
Map the smell / SOLID violation to candidate **refactoring techniques** and/or **design patterns**. The
roadmap lists every smell, every technique, and all ~22 design patterns; only a handful have a deep
`patterns/*.md` leaf, so for any other candidate, navigate to its refactoring.guru URL and `WebFetch`
it rather than assuming it isn't available. For each candidate, apply two guardrails before committing:

- **YAGNI / over-engineering check.** Does this actually need a pattern, or does it just need a smaller
  move (extract a function, rename, inline)? Prefer the smallest refactoring that resolves the
  diagnosis. A pattern is justified only by a *concrete* future need that already exists in the code,
  not a hypothetical one.
- **Idiom check.** Many GoF patterns are Java-shaped and collapse into a lighter idiom in the target's
  language: a function, a lookup table of functions, a closed union handled exhaustively, a structural
  type or protocol, a schema-inferred shape, a result-style return. Importing class/`implements`
  ceremony into a codebase built from functions and modules *creates* a smell. For **TypeScript**, see
  `references/typescript-idioms.md`; for **Python**, `references/pythonic-idioms.md`. Match examples
  to the target's language.

Record the chosen treatment **and the alternatives you rejected, with a one-line why** — this is the
visible reasoning that keeps the skill honest.

*Completion:* a chosen refactoring/pattern, the rejected alternatives, and a YAGNI + idiom justification.

### 4. Plan — write it down before touching code

Fill `templates/refactoring-plan.md` and write it to
`<RUN_DIR>/<work_id | slug>/refactoring-plan-<short>.md`. The plan lists the
diagnosis, the chosen fix, the rejected alternatives, the **incremental step sequence**, and the
safety-net status. These are local working artifacts — keep these `<RUN_DIR>/` paths out of any PR
description or commit message you later write.

*Completion:* plan written to the output path; step sequence is a list of individually-safe moves.

### 5. Establish the safety net — the hard gate

**Do not change the structure of code that isn't covered by a green test.** This is the one rule the
skill refuses to bend, because a refactor that silently changes behavior is worse than no refactor.

> ***No profile overrides this gate.*** A profile may name the commands; none can waive the green run.

**Decide which tests form the net with `helm:test-policy`** — which behaviours to pin, at which layer,
how many, and how they are named. The refactor adds no behaviour of its own, so the net covers what the
touched code already does; this step decides only that the net exists, green, before the first move.

- **Untested PoC code:** write characterization tests that pin *current* behavior first, following
  `superpowers:test-driven-development`, and run them with `<TEST_CMD>`.
- **Shipped feature:** run the existing suite; it must be green before you touch anything.
- **Where the project has a linter/formatter check (`<CHECK_CMD>`),** a green run of it is part of "same
  behavior, better structure": it can catch a way a "behavior-preserving" move silently isn't (in
  TypeScript, for example, a dangling un-awaited promise introduced while reshaping call sites).
- **Any test gate the repo already runs at session end** composes with this one; it does not replace it.
- **Tech-design mode:** there is no suite — instead the plan records the behavioral contract/invariants
  that the redesign must preserve, and the rationale goes in an ADR (reuse `domain-modeling`'s
  `ADR-FORMAT.md`).

*Completion:* a green safety net exists (or, for design mode, invariants are written), evidenced by a
real test run — not an assertion that tests "should" pass.

### 6. Apply — one move at a time, verify between

Execute the step sequence **incrementally**. After *each* refactoring move, re-run the relevant tests
and confirm green before the next move. Never batch several refactorings and verify once at the end —
when something breaks you won't know which move did it. Any code you write or edit passes through the
always-on `helm:code-style` baseline, and through the project's formatter/linter where it has one.

When the chosen fix is a **design pattern**, first `WebFetch` its refactoring.guru code example in the
**target language** (matching the target — see
`references/index.md` → *Code examples*) to ground the implementation shape, then write the project-specific
version in our own code. Read it for structure; don't copy it.

*Completion:* every step in the sequence applied, each followed by a green test run.

### 7. Verify & deliver

Confirm all three at the end:

- **Behavior preserved** — the suite (or characterization tests) is green and unchanged in intent.
- **Diagnosis resolved** — the smell/violation you named in step 2 is actually gone, not just moved.
- **No new smell introduced** — you didn't trade a Long Method for a gratuitous class hierarchy.

Produce the deliverable for the mode (edited code + plan, or revised design + ADR). Summarize what
changed and why in plain terms; cite the refactoring.guru pages you used.

*Completion:* the three checks pass; deliverable produced.

## Reference catalog — `references/`

Load on demand; the deepest detail is fetched live from refactoring.guru.

| File | Use it when |
|------|-------------|
| `references/index.md` | **Always, in step 3** — the roadmap (full catalog: every smell, technique, and all ~22 patterns + URLs) and the diagnosis → fix router. |
| `references/oop-foundations.md` | Step 2 — the cohesion / coupling fundamentals + a one-line SOLID naming that points into `solid.md`. |
| `references/solid.md` | Step 2–3 — the **deep SOLID chapter**: canonical violation→fix per principle in **TypeScript** (idiomatic, not Java-shaped) with a Python note, and the guru smell each maps to. Read when a diagnosis smells like SOLID and you want more than the one-liner — especially before a principle talks you into a class hierarchy. |
| `references/typescript-idioms.md` | Step 3, **TypeScript** — does this even want the class-based pattern, or a TS idiom (function / `Record` / discriminated union / structural type / schema-inferred shape / `Result`)? Covers function-first backends. |
| `references/pythonic-idioms.md` | Step 3, **Python** — the Python peer of the above: class-based pattern, or a Python idiom? |
| `references/patterns/<name>.md` | Step 3 — a deep write-up for *one* pattern. Only a few exist; the roadmap is the full list. For any pattern without a leaf, `WebFetch` its URL from the roadmap. |

When a leaf doesn't cover the depth you need, `WebFetch` the canonical refactoring.guru URL it links
(recurse into nested pages up to ~5 levels). Summarize what you learn in your own words; do not mirror
the page into our files.

## Templates — `templates/`

- `templates/refactoring-plan.md` — the working artifact filled in step 4 (before→after folds in here).
- `templates/pattern-entry.md` — the meta-template for adding a new `references/patterns/<name>.md` leaf,
  so the catalog stays structurally consistent as it grows.
- For tech-design mode, reuse `domain-modeling`'s `ADR-FORMAT.md` rather than inventing an ADR shape.

## How this composes with other skills

This skill owns intake, OOP/SOLID diagnosis, the catalog, fix selection, and the plan. Everything about
tests and style is a deferral — point, don't duplicate:

- **`helm:test-policy`** — which tests form the safety net: the behaviours to pin, their layer, how many,
  and their names. Its profile's **Commands** is `<TEST_CMD>`.
- **`helm:code-style`** — style baseline for any code emitted (always on). Its profile's **Tools**
  names the formatter/linter and `<CHECK_CMD>`.
- **`superpowers:test-driven-development`** — red→green discipline for the safety net, in any stack.
- **`domain-modeling` / `ADR-FORMAT.md`** — the ADR shape for tech-design mode.
- **`helm:harness-log`** — inside a Helm project, a choice later work must honour (tech-design mode's ADR,
  a pattern picked over its alternatives) is a decision the lead records there (a sub-agent reports it to its lead).

## Red flags — stop if you catch yourself doing these

- Reaching for a pattern before you've named a fundamental problem. (Diagnosis first.)
- Refactoring untested code and planning to "just check it works manually". (Characterization test first.)
- Translating a Java-style class hierarchy literally into a language that does not want it — reaching
  for `class`/`implements` where a function, a lookup table, or a closed union fits. (Check
  `typescript-idioms.md` or `pythonic-idioms.md` for the target's language.)
- Leaving an un-awaited async call behind while reshaping call sites. (Await it, return it, or discard
  it deliberately.)
- Batching many changes and verifying once at the end. (One move, verify, repeat.)
- Adding abstraction for a future that isn't in the code yet. (YAGNI — that's over-engineering, a smell.)

## Values

`<RUN_DIR>` (the scratch directory for the plan, never a tracked path) comes from profile
section **Values**. Where it gives none and the project's own instructions (its CLAUDE.md) name a
git-ignored folder for working documents, as a Helm project's do, use that. Where neither names one, ask
the user for the scratch directory rather than writing into a repository. The plan's path under it is
`<work_id | slug>/refactoring-plan-<short>.md`; **Values** may name a different layout (a subfolder per
purpose, say), and it then replaces this one.

`<TEST_CMD>` is the command `helm:test-policy`'s profile section **Commands** names, and `<CHECK_CMD>` the
check `helm:code-style`'s profile section **Tools** names — one place for each, not a copy
here. Where either is silent, take the command from the repository's own docs or manifest, saying which
you used.

<profile override_path="profile.md">
This skill states the defaults. That file, if it exists, inherits them and may replace any of
them. Read it before you act. Where it speaks about something this skill also covers, it wins.
Where it is silent, this skill still governs — a profile states differences, not a whole policy,
and an absent section is not an instruction to drop the default. If it names a path that is
missing, say so and use the default rather than guessing.
</profile>
