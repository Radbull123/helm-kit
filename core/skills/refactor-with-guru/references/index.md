# Catalog roadmap & router

This is the **map of the whole territory** and the diagnosis → fix **router**. Two rules for using it:

1. **refactoring.guru is the live navigation starting point.** This file lists the full catalog by
   name + URL so you always know what exists. For the real depth — the full write-up, the trade-offs,
   language-specific examples — `WebFetch` the linked page (recurse into its nested pages up to ~5
   levels). Summarize in your own words; never paste the site's prose or code into our files.
2. **The `patterns/*.md` leaves cover the 22 GoF patterns (TS-first) — smells and refactoring techniques
   do not.** Every GoF design pattern now has a local TS-first leaf (`patterns/<name>.md`), so the
   diagnosis→pattern step (Part 3) starts there. But Part 1 **code smells** and Part 2 **refactoring
   techniques** have *no* leaves — for those, this roadmap + refactoring.guru is the source. And for
   deeper detail, trade-offs, or a non-TS language on *any* entry, refactoring.guru stays the live source
   (rule 1); the leaves hold our own TS-first summary, not the whole treatment.

**Diagnosis-first.** You arrive here from a *symptom* (a smell or a SOLID violation), not by browsing
patterns. Start in Part 1 (smells), let it point you to candidate fixes in Parts 2–3, then apply the
YAGNI + idiom guardrails from `SKILL.md` step 3 before committing (`typescript-idioms.md` for TypeScript
code, `pythonic-idioms.md` for Python).

## Navigation hubs (start a live fetch here)

- Refactoring hub — <https://refactoring.guru/refactoring>
- Code smells hub — <https://refactoring.guru/refactoring/smells>
- Refactoring techniques catalog — <https://refactoring.guru/refactoring/catalog>
- Design patterns hub — <https://refactoring.guru/design-patterns>
- Design patterns catalog — <https://refactoring.guru/design-patterns/catalog>
- Classification of patterns — <https://refactoring.guru/design-patterns/classification>
- Why learn patterns / Criticism (the YAGNI counterweight) —
  <https://refactoring.guru/design-patterns/why-learn-patterns> ·
  <https://refactoring.guru/design-patterns/criticism>

### Code examples — fetch the implementation in the target language

Every pattern page has a **Code Examples** section with concrete implementations in multiple languages;
language indexes live at `https://refactoring.guru/design-patterns/<language>` — default to
`/design-patterns/typescript` for TypeScript targets, `/design-patterns/python` for Python. When you're
about to *implement* a pattern, `WebFetch` the example in the **target language** to ground the shape —
then write the project-specific version in our own code. Read the site's example for structure; never paste
it in.

---

## Part 1 — Code smells (where diagnosis starts)

Five families. Each smell links to its page; the "→ consider" column names *candidate* fixes (always
re-justify against YAGNI). Smell pages live under `https://refactoring.guru/smells/<name>`.

### Bloaters — code that has grown too big to handle
- **Long Method** — a method too long to grasp at a glance. → Extract Method; Replace Temp with Query; decompose conditionals.
- **Large Class** — a class doing too much. → Extract Class / Subclass; Extract Interface.
- **Primitive Obsession** — primitives standing in for small concepts (money as `int`, codes as `str`). → Replace Type Code with Class; Introduce Parameter Object; Replace Array with Object.
- **Long Parameter List** — too many parameters to track. → Introduce Parameter Object; Preserve Whole Object; Replace Parameter with Method Call.
- **Data Clumps** — the same group of fields travelling together everywhere. → Extract Class; Introduce Parameter Object; Preserve Whole Object.

### Object-Orientation Abusers — OO applied incompletely or wrongly
- **Switch Statements** — a `switch`/`if-elif` over a type code. → Replace Conditional with Polymorphism; Replace Type Code with Subclasses/State/Strategy.
- **Temporary Field** — a field set only in some circumstances. → Extract Class; Introduce Null Object.
- **Refused Bequest** — a subclass uses little of what it inherits. → Replace Inheritance with Delegation; push members down.
- **Alternative Classes with Different Interfaces** — two classes do the same job with different APIs. → Rename Method; Move Method; Extract Superclass.

### Change Preventers — one change forces many edits
- **Divergent Change** — one class changed for many different reasons. → Extract Class (split by reason for change).
- **Shotgun Surgery** — one change scattered across many classes. → Move Method/Field; Inline Class (consolidate).
- **Parallel Inheritance Hierarchies** — adding a subclass here forces one there. → Move Method/Field to collapse the duplication.

### Dispensables — things whose absence makes code cleaner
- **Comments** (compensating for bad code) — → Extract Method/Variable with intention-revealing names; Introduce Assertion.
- **Duplicate Code** — → Extract Method; Pull Up Method; Form Template Method; Substitute Algorithm.
- **Lazy Class** — a class that no longer earns its keep. → Inline Class; Collapse Hierarchy.
- **Data Class** — fields with getters/setters and no behavior. → Move Method (move behavior in); Encapsulate Field/Collection.
- **Dead Code** — → delete it (the suite proves it's safe).
- **Speculative Generality** — abstraction built for a future that never came (the YAGNI smell). → Collapse Hierarchy; Inline Class/Method; Remove Parameter.

### Couplers — excessive coupling between classes
- **Feature Envy** — a method more interested in another class's data than its own. → Move Method; Extract Method.
- **Inappropriate Intimacy** — two classes reaching into each other's internals. → Move Method/Field; Change Bidirectional Association to Unidirectional; Hide Delegate.
- **Message Chains** — `a.getB().getC().getD()`. → Hide Delegate; Extract Method.
- **Middle Man** — a class that only delegates. → Remove Middle Man; Inline Class.

---

## Part 2 — Refactoring techniques (the mechanical moves)

Six families. Most are small, behavior-preserving steps — prefer these over a pattern when one
resolves the diagnosis. Pages live under the techniques catalog; fetch for the step-by-step mechanics.

- **Composing Methods** — Extract Method, Inline Method, Extract Variable, Inline Temp, Replace Temp with Query, Split Temporary Variable, Replace Method with Method Object, Substitute Algorithm.
- **Moving Features Between Objects** — Move Method, Move Field, Extract Class, Inline Class, Hide Delegate, Remove Middle Man, Introduce Foreign Method, Introduce Local Extension.
- **Organizing Data** — Encapsulate Field, Encapsulate Collection, Replace Type Code with Class / Subclasses / State-Strategy, Replace Magic Number with Symbolic Constant, Replace Array with Object, Change Value to Reference (and back).
- **Simplifying Conditional Expressions** — Decompose Conditional, Consolidate Conditional Expression, Replace Nested Conditional with Guard Clauses, Replace Conditional with Polymorphism, Introduce Null Object, Introduce Assertion.
- **Simplifying Method Calls** — Rename Method, Add/Remove Parameter, Introduce Parameter Object, Preserve Whole Object, Separate Query from Modifier, Replace Constructor with Factory Method, Replace Error Code with Exception.
- **Dealing with Generalization** — Pull Up / Push Down Field & Method, Extract Subclass / Superclass / Interface, Collapse Hierarchy, Form Template Method, Replace Inheritance with Delegation (and back).

---

## Part 3 — Design patterns (the structural prescriptions)

All 22 GoF patterns, by family. Pages live under `https://refactoring.guru/design-patterns/<name>`.
Every pattern now has a **TS-first local leaf** (`†`) in `patterns/<name>.md` — read it first for the
idiomatic-TS shape and the collapse; `WebFetch` the URL for deeper detail, trade-offs, or a non-TS language.

### Creational — object-creation mechanisms
- **Factory Method †** — defer which class to instantiate to subclasses. — `/design-patterns/factory-method`
- **Abstract Factory †** — create families of related objects without naming concrete classes. — `/design-patterns/abstract-factory`
- **Builder †** — construct a complex object step by step. — `/design-patterns/builder`
- **Prototype †** — copy existing objects without coupling to their classes. — `/design-patterns/prototype`
- **Singleton †** — one instance, global access (use sparingly; often an anti-pattern). — `/design-patterns/singleton`

### Structural — composing objects into larger structures
- **Adapter †** — make an incompatible interface usable by a client. — `/design-patterns/adapter`
- **Bridge †** — split an abstraction from its implementation so they vary independently. — `/design-patterns/bridge`
- **Composite †** — treat individual objects and compositions uniformly (trees). — `/design-patterns/composite`
- **Decorator †** — add responsibilities by wrapping, same interface. — `/design-patterns/decorator`
- **Facade †** — a simple front over a complex subsystem. — `/design-patterns/facade`
- **Flyweight †** — share common state across many objects to save memory. — `/design-patterns/flyweight`
- **Proxy †** — a stand-in that controls access to another object. — `/design-patterns/proxy`

### Behavioral — responsibilities and communication between objects
- **Chain of Responsibility †** — pass a request along a chain of handlers. — `/design-patterns/chain-of-responsibility`
- **Command †** — wrap a request as an object (queue, undo, log). — `/design-patterns/command`
- **Iterator †** — traverse a collection without exposing its structure. — `/design-patterns/iterator`
- **Mediator †** — centralize chaotic many-to-many communication. — `/design-patterns/mediator`
- **Memento †** — capture and restore an object's state. — `/design-patterns/memento`
- **Observer †** — notify dependents when a subject changes. — `/design-patterns/observer`
- **State †** — change behavior when internal state changes (no big switch). — `/design-patterns/state`
- **Strategy †** — interchangeable algorithms behind one interface. — `/design-patterns/strategy`
- **Template Method †** — fix an algorithm's skeleton, let subclasses fill steps. — `/design-patterns/template-method`
- **Visitor †** — add operations over a class hierarchy without changing it. — `/design-patterns/visitor`

> Before applying *any* of these, run the guardrails: is a smaller refactoring (Part 2) enough, and
> does the target language actually want the class-based form or a lighter idiom? See
> `typescript-idioms.md` (TypeScript) or `pythonic-idioms.md` (Python).

---

## Quick router — common diagnosis → first thing to reach for

| Diagnosis (smell / violation) | Reach for first | Pattern only if… |
|------|------|------|
| `if/elif`/`switch` over a type code | Replace Conditional with Polymorphism | …the branches are open-ended behaviors → **Strategy** / **State** |
| Incompatible third-party / SDK shape | a mapper function (object-adapter) | …several consumers need one interface → **Adapter †** |
| God function / Long Method | Extract Method / Variable | (rarely a pattern) |
| Large Class doing many jobs | Extract Class (split by reason to change) | …a stable subsystem boundary emerges → **Facade** |
| Building a complex object in pieces | a keyword-arg constructor / dataclass | …truly multi-step optional assembly → **Builder** |
| Notify many on a change | a callback list / signal | …decoupled fan-out is core → **Observer** |
| Deep `a.b().c().d()` chains | Hide Delegate / Extract Method | (coupling fix, not a pattern) |
| Abstraction with no current user | delete it (Speculative Generality) | never — that's the over-engineering smell |
| Function returns `tuple[X, Y]` with role-distinct slots (a slot ignored on some path) | a result object — Replace Return Value with Result Object / Introduce Parameter Object | …the same field group recurs across many signatures → Extract Class (Data Clumps) |
| Re-deriving / re-querying data an earlier call already loaded and discarded | Preserve Whole Object — thread the loaded entity through the call chain | (data-flow fix, not a pattern) |
| Unexplained numeric bound / threshold in logic | Replace Magic Number with Symbolic Constant | never — naming the constant is enough |

> The bottom three rows have an always-on counterpart at *write* time, in any language:
> `helm:code-style` (name magic numbers, return a named result not a bare tuple). In TypeScript the
> native forms are a named `const`, a typed result object / discriminated union instead of a positional
> tuple, and — where the project has a schema library — a schema-inferred type instead of loose
> primitives. This router is the *refactor*-time lens for reshaping existing signatures and data flow
> across a module — same antipattern, deeper angle.
