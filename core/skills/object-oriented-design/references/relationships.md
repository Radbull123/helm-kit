# Object relationships — choosing the edge

Used in **step 3 (Model the relationships)**. The type of edge between two objects encodes **ownership and
lifetime**, not just "these two are connected". Choosing wrong bakes coupling into the architecture that
`helm:refactor-with-guru` later has to unpick — so decide deliberately here.

## The four kinds, weakest to strongest coupling

| Relationship | Semantics | Lifetime | Mermaid arrow | Example |
|--------------|-----------|----------|---------------|---------|
| **Association** | A uses/knows B | independent | `-->` | an `OrderService` calls a `PricingClient` |
| **Aggregation** | A has-a B, B can outlive A | independent | `o--` | a `Team` has `Player`s (players exist without the team) |
| **Composition** | A owns B, B dies with A | bound | `*--` | an `Invoice` owns its `LineItem`s (delete invoice → line items gone) |
| **Inheritance** | B is-a A | n/a | `<|--` | a `PayPalGateway` is-a `PaymentGateway` |

The first three are all *has-a / uses-a* forms — B is a collaborator held by A. Inheritance is the odd one
out: it's *is-a*, a subtype relationship, and it's the one to be most suspicious of (below).

## Aggregation vs composition — the lifetime test

Both are "has-a". The distinguishing question is **ownership of lifecycle**:

- If B is created by A and cannot meaningfully exist once A is gone → **composition** (`*--`). The parts
  are constituent: `Invoice`→`LineItem`, `Order`→`OrderLine`.
- If B is handed to A and continues to exist independently → **aggregation** (`o--`). The parts are
  shared/borrowed: a `Library` aggregates `Book`s that live in their own store.

When in doubt, ask "if I delete A, should B be deleted too?" Yes → composition; no → aggregation. Getting
this right is what makes the object model match the data model instead of fighting it.

## Prefer composition over inheritance

Inheritance is the strongest coupling in the table: the subclass depends on the superclass's internals and
must honor its entire contract (that's the **Liskov** tell — see the `helm:refactor-with-guru` skill's
`references/solid.md`). It's the right tool only when a **behavior-honest is-a** holds: every place that
uses the base can use the subtype *without surprise*.

Default to composition — hold a collaborator and delegate to it — because:

- It's swappable: the collaborator can be injected (Dependency Inversion) and faked in tests.
- It doesn't leak the collaborator's whole surface into your type (avoids the fat-inheritance / Refused
  Bequest smell).
- It composes many behaviors without a combinatorial class explosion.

Reach for inheritance only when the subtype genuinely *is* the base type behaviorally and you need
polymorphic substitution. If you're inheriting just to reuse a couple of methods, that's a **has-a**
wearing an **is-a** costume — use composition.

```mermaid
classDiagram
    class PaymentGateway {
        <<interface>>
        +pay(amountMinor) Promise~void~
    }
    class PayPalGateway {
        +pay(amountMinor) Promise~void~
    }
    class OrderService {
        +checkout(order) Promise~void~
    }
    class Invoice {
        +total() number
    }
    class LineItem {
        +price number
    }
    PaymentGateway <|-- PayPalGateway : is-a (inheritance)
    OrderService --> PaymentGateway : uses (association)
    Invoice *-- LineItem : owns (composition)
```

## The diagram is language-neutral — the code edge is usually looser

Model the relationship honestly on the diagram (it documents intent and lifetime). But an arrow rarely
becomes a nominal construct in code — re-check at the handoff.

Two languages as examples; any other language asks the same questions of its own idioms.

**In TypeScript:**

- An **association** to an *interface* is usually a **structural type parameter**
  (`{ priceOn(day): number }`) or a value passed in through a context object — not a class you
  `extends`. You depend on a shape, passed in (guru `references/typescript-idioms.md`).
- **Inheritance** for polymorphism is frequently unnecessary: a **discriminated union** (for a closed set
  of variants, with an exhaustive `switch`) or plain structural typing gives substitution without a
  nominal hierarchy.
- **Composition** is just holding the collaborator — as a field, a closure, or a function parameter — and
  delegating. In a function-first codebase a module composes functions; it doesn't subclass.
- The honest `class` cases: an **entity with mutable identity** you carry across calls, or a custom error
  (`class NotFoundError extends Error`).

**In Python:**

- An **association** to an *interface* → a `typing.Protocol` parameter.
- **Inheritance** → often unnecessary (duck typing + `Protocol`; an `Enum` or tagged dataclasses with
  `match` for a closed set).
- **Composition** → hold the collaborator as an attribute, or pass it as a parameter.
- The honest `class` cases are the same: an entity with mutable identity, or a custom exception. See guru
  `references/pythonic-idioms.md`.

So the diagram's inheritance arrow rarely must become `class Sub extends Base` (or `class Sub(Base)`).
