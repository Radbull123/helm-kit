# Diagrams — which mermaid answers which question

Used in **steps 3–4**. Gate 2 makes diagrams mandatory, but a diagram is only useful if it's the *right
kind* for the question you're answering. Each diagram type below answers a distinct question; the copy-paste
templates are starting points, not decoration.

| Diagram            | Answers                                                                 | Draw it in                   |
| ------------------ | ----------------------------------------------------------------------- | ---------------------------- |
| **Class**    | What are the objects, their responsibilities, and how are they related? | step 3 (always)              |
| **Sequence** | For this flow, who sends what message to whom, in what order?           | step 4 (per key flow)        |
| **State**    | For this object, what states does it move through and on what events?   | step 4 (per stateful object) |
| **Activity** | For this workflow, what happens in what order — including branches and *parallel* work? | step 4 (only when a flow has concurrency or spans objects/actors a sequence diagram renders poorly) |

The purpose split in one line: **use case** = what the system offers externally (requirements-phase — if you
need one, you're upstream of this skill); **class** = how it's structured; **sequence** = who talks to whom
for one flow; **state** = one object's lifecycle; **activity** = a cross-object workflow with branching and
concurrency.

## Class diagram — the structural spine

Show each object's key attributes and operations, and the relationship arrows from
`references/relationships.md` (`-->` association, `o--` aggregation, `*--` composition, `<|--`
inheritance, `..|>` realizes-interface).

```mermaid
classDiagram
    class ItineraryService {
        +build(tripId) Promise~Itinerary~
    }
    class Itinerary {
        +tripId string
        +legs Leg[]
        +totalMinutes() number
    }
    class Leg {
        +departsAt string
        +durationMinutes number
    }
    class RouteSource {
        <<interface>>
        +durationBetween(from, to) number
    }
    ItineraryService --> RouteSource : uses
    ItineraryService --> Itinerary : produces
    Itinerary *-- Leg : owns
```

## Sequence diagram — does the collaboration actually work?

Trace one flow end to end. This is where a missing responsibility or an awkward round-trip surfaces — if an
object has to reach back three times for data, the responsibilities are probably misplaced.

```mermaid
sequenceDiagram
    actor User
    participant API as ItineraryService
    participant Src as RouteSource
    participant I as Itinerary
    User->>API: build(tripId)
    API->>Src: durationBetween(from, to)
    Src-->>API: minutes
    API->>I: new Itinerary(legs)
    I-->>API: itinerary
    API-->>User: itinerary
```

## State diagram — the lifecycle of a stateful object

For any object that behaves differently depending on where it is in its life (an approval, an order, a
session), draw the states and the events that transition between them. A missing or dead-end transition is
a design bug you want to catch here, not in production.

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> PendingApproval: submit
    PendingApproval --> Approved: approve
    PendingApproval --> Draft: reject
    Approved --> Published: publish
    Published --> [*]
```

## Activity diagram — a workflow with branches and parallel work

Reach for this only when a flow needs what a sequence diagram renders poorly: real branching and
**concurrency** (fork/join). If the flow is a straight message exchange, a sequence diagram is clearer —
don't draw both for the same flow. Mermaid has no dedicated activity type; a flowchart with a fork/join
pair expresses it.

```mermaid
flowchart TD
    Start([start]) --> Validate[validate order]
    Validate --> OK{valid?}
    OK -->|no| Reject[reject with reason] --> Done([end])
    OK -->|yes| Fork[/fork/]
    Fork --> Ship[ship order]
    Fork --> Notify[notify customer]
    Ship --> Join[\join\]
    Notify --> Join
    Join --> Done
```

---

## The four OOP pillars — the design vocabulary (recreated as mermaid)

These are the concepts you *apply* while designing; the deep definitions live in the `helm:refactor-with-guru`
skill's `oop-foundations.md`. The figures here are the quick visual reference.

**Encapsulation** — bundle data with the methods that guard it; expose an interface, hide the internals.

```mermaid
classDiagram
    class Car {
        -speed number
        -fuelLevel number
        +accelerate() void
        +brake() void
        +refuel(litres) void
    }
    note for Car "private state (-), public behavior (+):\ncallers change speed only through accelerate()/brake()"
```

**Abstraction** — expose the essential shape, hide the specifics behind a common interface.

```mermaid
classDiagram
    class Animal {
        <<interface>>
        +makeSound() string
    }
    Animal <|.. Dog
    Animal <|.. Cat
    note for Animal "clients depend on Animal, not on Dog/Cat specifics"
```

**Inheritance** — a subtype specializes a base (use only when the is-a is behavior-honest; see
`relationships.md`).

```mermaid
classDiagram
    class Vehicle {
        +make string
        +model string
    }
    Vehicle <|-- Car
    Vehicle <|-- Bike
```

**Polymorphism** — one interface, many implementations; callers work against the base type.

```mermaid
classDiagram
    class Animal {
        <<interface>>
        +makeSound() string
    }
    Animal <|.. Dog : makeSound() -> "Woof"
    Animal <|.. Cat : makeSound() -> "Meow"
```

## Mermaid tips that save rework

- Mark interfaces/abstracts with `<<interface>>` / `<<abstract>>` — it makes the abstraction visible.
- Use `~T~` for generics (`list~Leg~`) — angle brackets break the parser.
- Keep one flow per sequence diagram; if it needs `alt`/`loop` blocks everywhere, the flow is doing too much.
- Prefer several small focused diagrams over one wall-sized diagram — the reader scans, they don't study.
