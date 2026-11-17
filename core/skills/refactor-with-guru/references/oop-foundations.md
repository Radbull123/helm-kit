# OOP foundations — the diagnostic lens

Use this in **step 2 (Diagnose)**. The job here is to name the *problem* in fundamentals before
reaching for any fix. If you can't articulate a fundamental problem in these terms, there may be
nothing to refactor — and adding structure anyway is the Speculative Generality smell.

The four object pillars (encapsulation, abstraction, inheritance, polymorphism) are the vocabulary;
**cohesion, coupling, and SOLID** are the measuring sticks you actually diagnose with. They're
language-agnostic — they apply equally to TypeScript, Python, and a design doc.

## Cohesion & coupling — the two dials

- **Cohesion** = how single-purpose a unit is. High cohesion: a function/class does one thing, and
  everything in it serves that thing. Low cohesion shows up as Long Method, Large Class, Divergent
  Change.
- **Coupling** = how much one unit depends on the internals of another. Loose coupling: units talk
  through narrow, stable interfaces. Tight coupling shows up as Feature Envy, Inappropriate Intimacy,
  Message Chains, Shotgun Surgery.

The whole game is **high cohesion, loose coupling**. Most refactorings move one of these dials in the
right direction. Name which dial is wrong, and the candidate fixes in `index.md` follow.

## SOLID — five named failure modes

The other measuring stick. Diagnose by asking which principle is violated, *where*, and *how you can
tell* — **S**ingle Responsibility (one reason to change), **O**pen/Closed (extend without editing),
**L**iskov Substitution (a subtype surprises no caller), **I**nterface Segregation (no forced-stub
methods), **D**ependency Inversion (policy depends on an abstraction, not a concretion).

That's the vocabulary. The full chapter — the per-principle tell, a violation→fix in **TypeScript** (the
idiomatic fix *and* the Java-shaped one it isn't, plus a Python note), the guru smell each maps to,
and the fix router — is **`solid.md`**. Open it in step 2 whenever a diagnosis smells like SOLID; don't
rely on this one-liner alone.

## Two cautions that keep this honest

These apply to cohesion/coupling and SOLID alike:

1. **A principle is a smell-detector, not a quota.** You are not trying to "score 5/5 SOLID". You're
   using these lenses to *spot and name* a concrete pain in *this* code. No pain, no refactor.
2. **The lens describes goals, patterns are one means.** Many fixes are plain refactorings (extract,
   rename, inject) — not GoF patterns. Reach the pattern only when the diagnosis genuinely calls for
   it, and after the idiom check (`typescript-idioms.md` for TypeScript, `pythonic-idioms.md` for
   Python). For the principled "don't over-apply" argument, see refactoring.guru's *Criticism of
   patterns*: <https://refactoring.guru/design-patterns/criticism>.
