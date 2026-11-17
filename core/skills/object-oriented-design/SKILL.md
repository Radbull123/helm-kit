---
name: object-oriented-design
description: >-
  Use when the user has settled requirements and now wants to plan the internal structure of code that
  doesn't exist yet — figuring out what objects, classes, or components they need and how those pieces
  should interact, collaborate, or "talk to each other," *before* they start coding. Triggers on explicit
  and plain phrasings alike: "design the object model for X", "what classes/objects do I need", "how should
  these pieces be structured", "before I start coding, help me lay out the objects and how they
  communicate", "should this be composition or inheritance", "draw the class/sequence/state diagram",
  "architect this feature/subsystem". Fire even when they never say "design" or "OOD" — describing
  requirements and asking how to organize code into objects is this skill. Do NOT use to restructure code
  that ALREADY exists (`helm:refactor-with-guru`), to decide *what* to build (`superpowers:brainstorming`), or to pin down
  domain vocabulary/ADRs (`domain-modeling`).
---

# Object-Oriented Design

Shape the **structure of a system that doesn't exist yet** — objects, their responsibilities, how they
collaborate, the interfaces between them, and how behavior flows — *before* a line of implementation is
written. This is the counterpart to `helm:refactor-with-guru`: same OOP/SOLID vocabulary, opposite phase.
It does not know your stack or where your project keeps design docs — your profile supplies that.

> **OOD vs OOP — the phase distinction this skill is built on.**
> **OOD (this skill)** is *conceptual and architectural*: define the system's objects (responsibilities,
> collaborations, interfaces), their relationships, behavior models, and high-level structure **before
> committing to code or language features**. **OOP** is the *concrete implementation*: language constructs
> (classes, inheritance, polymorphism, encapsulation) and idioms that realize the design in code, handle
> memory/efficiency, and satisfy runtime constraints. This skill stops at the design; `helm:refactor-with-guru`
> and the planning skill own everything after it.

Three things make this skill trustworthy rather than a diagram-generator:

1. **Responsibilities before classes.** You decide *what each object is responsible for and who it
   collaborates with* before you name a class or reach for a pattern. A class list drawn without a
   responsibility model is how designs grow God Objects that look organized.
2. **Design is implementation-independent, but not idiom-blind.** The model is language-neutral, but the
   moment it implies code it inherits the `helm:refactor-with-guru` guardrails: prefer composition over
   inheritance, don't design a Java-shaped class hierarchy the target language doesn't want (a closed
   union or a module of functions is often the honest unit — see the guru skill's idiom file for the
   target's language), YAGNI over speculative abstraction.
3. **Every design artifact is a mermaid-bearing document in `<RUN_DIR>/` — never in a repo the project
   did not choose for it.** A design with no diagram is prose pretending to be architecture; a design
   dropped into a source repo nobody chose is scope leak. Both are hard gates below.

> **"Objects" are not always classes.** Many codebases are built from modules of functions rather than
> class graphs — a function-first TypeScript backend, a Python service of plain modules. There the
> "object model" you design often materializes as **modules of functions**, **data shapes** (inferred
> from a schema library or data layer, where the project has one), and **closed unions or enums** for
> fixed variant sets — with a `class` reserved for an entity with mutable identity or a custom error. In a
> codebase built around classes, the model maps onto classes directly. Either way the OOD discipline
> holds: you still assign responsibilities, choose collaborations and relationships, and model behavior
> with diagrams — you're just honest that the *unit* carrying a responsibility may be a module or a union
> type, not a class. Design the responsibilities first; pick the construct at the idiom check (the guru
> skill's `typescript-idioms.md` or `pythonic-idioms.md`, matching the target).

> *Profile section **Stack** replaces the paragraph above. It names the project's languages, which one is
> the default target, and what its backend is built on.*

This skill is a **process** (the loop) that leans on a **shared catalog** it does *not* duplicate: the
`helm:refactor-with-guru` skill's `references/` (`oop-foundations.md`, `solid.md`, `index.md`, and the
language-idiom guards `typescript-idioms.md` / `pythonic-idioms.md`) is the single source of truth for
SOLID, code smells, the GoF patterns, and whether the model wants a class or a lighter idiom. **One
catalog, two consumers** — the guru skill applies it to existing code; this skill applies it to greenfield
structure. Read those leaves for definitions; this skill's own `references/` holds only what's
design-specific (relationships, diagram selection, anti-patterns).

## Two hard gates

**Gate 1 — Output location.**

> *Profile section **Values** replaces this location. A project that keeps design docs in its repository
> (`docs/design/`, reviewed with the change) names that path as `<RUN_DIR>`, and a doc written there is its
> deliverable, not a leak. It cannot make the location ad hoc: a repo path the profile does not name is
> still refused.*

Every artifact this skill produces goes to `<RUN_DIR>/<work_id | slug>/architecture/`. Unless the
profile names an in-repo `<RUN_DIR>`, writing an architecture doc into a tracked repo (a tracked source
repo or any worktree of it) is **prohibited — even if a skill this one defers to has an in-repo
convention** (e.g. `domain-modeling` writes ADRs into `docs/adr/`; this skill does not follow it into the
repo). A design doc left in a working tree shows up in `git status`, and from there it is one careless
`git add` away from riding along with the change. By default design output is *exploration*, a
working artifact, not a committed deliverable. If asked to write into a repo path the profile does not
name, refuse in one line and write to the `<RUN_DIR>/` path instead; promoting anything into the repo is a
separate, deliberate act the user takes later.

**Gate 2 — Mermaid is mandatory.**

> ***No profile overrides this gate.*** A design with no diagram is prose pretending to be architecture
> in every project; a profile can move the document, never make a diagram optional.

No architecture document ships prose-only. Structure → a mermaid
**class diagram**; each key flow → a **sequence diagram**; every stateful object → a **state diagram**.
Diagrams are the deliverable, not decoration — they're the only representation that makes collaborations
and behavior legible before code. `references/diagrams.md` has copy-paste templates for all three.

## The loop

Work through these in order. Each step names its completion criterion — don't advance until it's met.

### 1. Intake — scope the design, set the output path

Establish these before designing:

- **Is this even LLD-scope?** Quick boundary test: a component's *externally visible interface* and
  which components exist at all belong to **architecture/HLD** — out of scope here (flag it, don't design
  it). A component's *internals* — objects, responsibilities, collaborations, algorithms — are **this
  skill**. Language style, linting, error-handling mechanics are **implementation** — downstream. The
  deliverable standard that follows: a design a developer can code from *without re-deciding structure*.
- **What's being designed, and is there code already?** Name the boundary and pick the target:
  - **Greenfield** — a new feature, subsystem, or cross-service flow. No code yet; nothing to preserve.
  - **Redesign of existing code** — the current approach is structurally wrong and you're reconceiving
    its object model to make it robust/maintainable. This is *not* a local refactor (a single catalog
    move — that's `helm:refactor-with-guru` alone); it's producing a *target* model to migrate toward. When
    the target is a redesign, one extra obligation kicks in: **capture the current behavior as invariants
    first** (the existing behavior is the contract), so the new model is behavior-honest — and the
    deliverable must name the migration handoff to `helm:refactor-with-guru`, which executes the change as
    incremental, test-gated moves (the tests that pin those invariants are chosen there, with
    `helm:test-policy` — not here). OOD draws *where you're going*; the guru skill guarantees you get there
    without breaking anything. If you *can't* name a target structure beyond a single catalog move, this
    isn't a redesign — route straight to `helm:refactor-with-guru`.
- **What's already fixed upstream** — this skill assumes the *what* is decided. If intent/requirements
  are still fuzzy, stop and route to `superpowers:brainstorming` first; if domain vocabulary is unsettled, pull it
  from `domain-modeling`'s `CONTEXT.md` (don't re-invent terms). OOD designs the *how-structured*, not
  the *whether*.
- **The output path** — capture the work's id (inside a Helm project, the feature id `<PREFIX>-nnn`;
  else a ticket id if there is one, `PROJ-123`) or derive a kebab **slug**; the
  design doc lands at `<RUN_DIR>/<work_id | slug>/architecture/design-<short>.md`. Never block on a
  missing id — fall back to the slug and tell the user the path. (Gate 1.)

*Completion:* boundary named, target picked (greenfield vs redesign — and for redesign, current-behavior
invariants captured), upstream inputs confirmed fixed, output path chosen (a `<RUN_DIR>/` path).

### 2. Find the objects & assign responsibilities

Read the requirements/domain and extract candidate objects — a noun/verb pass is the classic start
(nouns → candidate objects, verbs → candidate responsibilities), but treat it as a prompt, not a rule.
For each candidate, write down **what it is responsible for** and **what it must know or do**. The test
is cohesion: an object should have one clear job. If a candidate's responsibilities only connect with
"and", split it now — that's a God Object forming (see `references/anti-patterns.md`).

Reach for the SOLID lens here already: **Single Responsibility** is a design-time question, not just a
refactor-time one (the guru skill's `references/solid.md` has the tell).

*Completion:* a list of candidate objects, each with a one-line responsibility that contains no "and".

### 3. Model the relationships

Decide how the objects connect. The four kinds — **association**, **aggregation**, **composition**,
**inheritance** — carry different lifetime and ownership semantics, and choosing wrong bakes coupling
into the architecture. **Prefer composition over inheritance** unless a genuine, behavior-honest *is-a*
holds (the LSP tell in `solid.md` is the check). `references/relationships.md` gives the decision guide.

Render the result as a **mermaid class diagram** (Gate 2) — classes, their key attributes/operations,
and the relationship arrows. This is the structural spine of the design doc.

*Completion:* a mermaid class diagram showing every object and a justified relationship type for each edge.

### 4. Model the behavior

Structure alone doesn't show whether the design *works*. For each important flow, draw a **mermaid
sequence diagram** showing which objects send which messages in what order — this is where a missing
responsibility or an awkward collaboration surfaces. For any object with a non-trivial lifecycle, draw a
**mermaid state diagram**. `references/diagrams.md` covers which diagram answers which question.

*Completion:* a sequence diagram per key flow, and a state diagram for each stateful object.

### 5. Apply the catalog by design intent

Now — and only now, with responsibilities and collaborations on the page — check the design against the
shared catalog:

- **SOLID on the design** — walk the five principles against the model (guru `references/solid.md`). Do
  any two responsibilities want to change for different reasons (SRP)? Will a new variant force editing
  an existing object (OCP)? Is a subtype behaviorally honest (LSP)?
- **Pattern by intent** — a design pattern earns its place only when the *design* reveals the need
  (open-ended variants → Strategy; a stable subsystem seam → Facade; a fan-out notification → Observer).
  Route into the catalog with the three-question triage first: is the problem about object **creation**
  (→ Creational family), object **assembly/structure** (→ Structural), or object **interaction/
  communication** (→ Behavioral)? Then fetch the specific candidates from guru `references/index.md`;
  never introduce a pattern the requirements don't demand yet — that's Speculative Generality, the
  design-time YAGNI failure.
- **Idiom check** — before the model implies a class hierarchy, confirm the target language actually
  wants it. A function, a lookup table of functions, a closed union handled exhaustively, or a
  structural type is often the honest unit — not a class. In TypeScript that is a `Record<Key, Fn>`, a
  discriminated union + exhaustive `switch`, a structural type (guru `references/typescript-idioms.md`);
  in Python a function / `Protocol` / dict (guru `references/pythonic-idioms.md`). For another language,
  ask the same question of its own idioms.

Record the chosen patterns *and the ones you considered and rejected, one line each* — the visible
reasoning that keeps a design honest.

*Completion:* SOLID walked against the model; any pattern chosen has a design-intent justification and a
YAGNI + idiom check; rejected alternatives noted.

### 6. Anti-pattern check

Before delivering, scan the model for the classic design-time failures — **God Object** (one object doing
everything), **Object Orgy** (objects reaching into each other's internals), **Lava Flow** (speculative
structure kept "just in case"), **Spaghetti** (no clear collaboration flow). These are the same defects
as guru code smells, one phase earlier — `references/anti-patterns.md` maps each to its guru smell and its
fix. Catching a God Object on the diagram is far cheaper than refactoring one out of shipped code.

*Completion:* the model is checked against the anti-pattern list; any hit is resolved or explicitly accepted.

### 7. Deliver & hand off

Fill `templates/design-doc.md` and write it to
`<RUN_DIR>/<work_id | slug>/architecture/design-<short>.md` (Gate 1) — responsibilities, the mermaid
class/sequence/state diagrams, chosen patterns + rejected alternatives, and the anti-pattern check. Then
name the **handoff**:

- **→ the planning skill / `superpowers:writing-plans`** — turn the object model into an ordered implementation plan.
- **→ `helm:refactor-with-guru`** — once code exists, this is the skill that keeps the *structure* honest as it
  evolves (and shares this skill's catalog, so the vocabulary carries over intact).
- **→ `domain-modeling`** — if the design surfaced a decision worth an ADR or a new ubiquitous term, that's
  where it's recorded (and it may write into the repo — this skill writes only where Gate 1 says).
- **→ `helm:harness-log`** — inside a Helm project, the structure chosen over its rejected alternatives is
  a decision: the lead records it there (a sub-agent reports it to its lead); the design doc stays a working document.

*Completion:* design doc written to the `<RUN_DIR>/` path with all mandated diagrams; downstream handoff named.

## Reference catalog

**Shared catalog (single source of truth) — the `helm:refactor-with-guru` skill's `references/`:**

| File (in `refactor-with-guru/references/`) | Use it when |
|------|------|
| `oop-foundations.md` | Cohesion/coupling fundamentals + the SOLID naming (step 2, 5). |
| `solid.md` | The deep SOLID chapter — the tell + violation→fix per principle (step 2, 5). |
| `index.md` | The smell / refactoring / GoF-pattern roadmap + router (step 5). |
| `typescript-idioms.md` | **TypeScript** — does the model want a class, or a TS idiom (function / `Record` / discriminated union / structural type / schema-inferred shape)? (step 5). |
| `pythonic-idioms.md` | **Python** — does the model want a class, or a function/`Protocol`/dict? (step 5). |

**This skill's own `references/` (design-specific only):**

| File | Use it when |
|------|------|
| `references/relationships.md` | Step 3 — association vs aggregation vs composition vs inheritance, and prefer-composition. |
| `references/diagrams.md` | Steps 3–4 — which mermaid diagram answers which question, with copy-paste templates and the OOP-pillar figures. |
| `references/anti-patterns.md` | Step 6 — God Object / Object Orgy / Lava Flow / Spaghetti → their guru-smell equivalents and fixes. |

## Templates

- `templates/design-doc.md` — the deliverable, filled in step 7 and written to the `<RUN_DIR>/` path. Has the
  mandatory mermaid slots pre-stubbed (Gate 2).

## How this composes with other skills

This skill owns the design walk, the object model, and the diagrams. Everything around it is a deferral —
point, don't duplicate:

- **`superpowers:brainstorming`** — upstream; decides *what* to build. OOD starts once that's settled.
- **`domain-modeling`** — ubiquitous language + ADRs (may write in-repo; this skill writes only where Gate 1 says).
- **`helm:refactor-with-guru`** — the downstream, existing-code sibling; shares this skill's SOLID/pattern catalog.
- **the planning skill / `superpowers:writing-plans`** — turn the object model into an implementation plan.
- **`helm:code-style`** — applies later, when the design becomes code (its profile names the
  formatter/linter); irrelevant to the model itself.

> *Profile section **Composes with** adds to this list — for instance, which skill is "the planning
> skill" here. It does not remove any entry above.*

## Red flags — stop if you catch yourself doing these

- Drawing a class diagram before writing down responsibilities. (Responsibilities first — step 2.)
- Reaching for inheritance because two things "feel related". (Prefer composition; run the LSP tell.)
- Designing a class hierarchy for a *closed* set of variants a tagged union or enum would model with
  checked exhaustiveness. (See the idiom file for the target's language.)
- Adding a pattern or an interface for a variant the requirements don't contain yet. (Speculative
  Generality — the design-time YAGNI failure.)
- Writing an architecture doc as prose with no diagram. (Gate 2 — mermaid is the deliverable.)
- Saving the design into a tracked repo path the profile does not name. (Gate 1 — `<RUN_DIR>/<work_id | slug>/architecture/` only.)
- Re-explaining SOLID or a pattern in this skill's files. (One catalog — read the guru references.)

## Values

`<RUN_DIR>` — the directory design docs are written under — comes from profile section **Values**. By
default it is a scratch directory outside any tracked repository; a project that keeps design docs in its
repository names that path instead (Gate 1). Where it gives none and the project's own instructions (its
CLAUDE.md) name a git-ignored folder for working documents, as a Helm project's do, use that: it stays out
of `git status`, so Gate 1 holds. Where neither names one, ask the user for a scratch directory
rather than writing into a repository, and tell them the path you used.

<profile override_path="profile.md">
This skill states the defaults. That file, if it exists, inherits them and may replace any of
them. Read it before you act. Where it speaks about something this skill also covers, it wins.
Where it is silent, this skill still governs — a profile states differences, not a whole policy,
and an absent section is not an instruction to drop the default. If it names a path that is
missing, say so and use the default rather than guessing.
</profile>
