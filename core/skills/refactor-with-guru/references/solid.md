# SOLID — the deep chapter

The five SOLID principles are the **diagnostic vocabulary** this skill leans on hardest. This chapter is
the single home for them: for each principle you get the tell, the canonical textbook violation→fix **in
runnable TypeScript** (the default), **which refactoring.guru smell it actually
presents as**, the guru refactoring/pattern that resolves it, and — the part that keeps us honest — **how
the fix really lands in idiomatic TS**, which is almost never the Java-shaped "introduce an interface"
answer the textbooks reach for. Each principle closes with a one-line **Python form** for the
Python code; the deep Python collapse philosophy is in `pythonic-idioms.md`.

`oop-foundations.md` carries the cohesion/coupling fundamentals and a one-line SOLID pointer back here.
Read this chapter when a diagnosis smells like SOLID and you want more than a one-liner — especially
before you let a principle talk you into a class hierarchy.

## How to read the examples

Each principle below shows the **violation** and the **idiomatic TypeScript fix**, and names the
Java-shaped fix the textbooks reach for so you can see *why we don't copy it*. Three reasons the idiomatic
column matters:

1. **The fix is usually smaller than "add an interface".** Most SOLID repairs are plain refactorings —
   Extract Function, split a module, inject a dependency, split a signature — not a new abstraction layer.
   Reaching for an interface first is how obeying SOLID *produces* Speculative Generality.
2. **TypeScript is structurally typed and has first-class functions + discriminated unions.** A Java
   `interface` with one method is a TS function type. A Strategy family is a `Record` of functions. A
   closed set of variants is a discriminated union with an exhaustive `switch` — polymorphism the compiler
   *checks*, no nominal hierarchy. Importing Java class ceremony *creates* the OO-Abuser smells this
   catalog warns about. Always run the `typescript-idioms.md` check before committing to the class form.
3. **A principle is a smell-detector, not a quota.** You're not scoring 5/5 SOLID. You use it to *name a
   concrete pain in this code*. No pain, no refactor — see refactoring.guru's
   [*Criticism of patterns*](https://refactoring.guru/design-patterns/criticism) for the YAGNI argument.

---

## S — Single Responsibility

**A unit should have one reason to change.**

- **Tell:** you can only describe the unit with "and" — it authenticates *and* logs, it parses *and*
  validates *and* persists. A change driven by reason A puts reason B's code at risk.

Violation — one function, two reasons to change (auth policy *and* log format):

```typescript
async function authenticate(username: string, password: string): Promise<boolean> {
  // ... verify credentials ...
  await fs.appendFile("activity.log", `login attempt for ${username}\n`);
  return true;
}
```

Idiomatic fix — split the responsibilities into cohesive **modules of functions**; a class is only worth
it if the responsibility carries mutable state:

```typescript
// activity-log.ts
export const logActivity = (message: string): Promise<void> =>
  fs.appendFile("activity.log", `${message}\n`);

// auth.ts
import { logActivity } from "./activity-log";

export async function authenticate(username: string, password: string): Promise<boolean> {
  // ... verify credentials ...
  await logActivity(`login attempt for ${username}`);
  return true;
}
```

- **In the guru catalog:** the **Large Class** / **Divergent Change** smell.
  → fix with **Extract Class** (split by reason-to-change) — in TS usually **Extract Function / split the
  module**. <https://refactoring.guru/smells/large-class> · <https://refactoring.guru/smells/divergent-change>
- **TS reality:** "a separate responsibility" almost always means a separate **module or function**, not a
  new class — two functions in `auth.ts` and `activity-log.ts` satisfy SRP with no ceremony. Reach for a
  class only when the responsibility carries state. Watch the inverse smell: splitting into anemic
  data-only types with the behavior elsewhere is low cohesion wearing an SRP costume.
- **Python form:** same shape — two functions in `auth.py` / `activity_log.py`; see
  `pythonic-idioms.md`.

## O — Open/Closed

**Open for extension, closed for modification.**

- **Tell:** adding a new variant forces you to edit an existing `switch` rather than adding a new, isolated
  unit. Every new case reopens — and risks — working code.

Violation — a new country edits the calculator:

```typescript
function shippingCost(country: string, weightKg: number): number {
  switch (country) {
    case "US": return weightKg * 1.0;
    case "CA": return weightKg * 1.5;
    case "UK": return weightKg * 2.0;
    default: throw new Error(`unsupported country: ${country}`);
  }
}
```

Idiomatic fix — a per-country *rate* is **data, not polymorphism**; a lookup beats a class hierarchy:

```typescript
const RATE_PER_KG: Record<string, number> = { US: 1.0, CA: 1.5, UK: 2.0 };

const shippingCost = (country: string, weightKg: number): number => {
  const rate = RATE_PER_KG[country];
  if (rate === undefined) throw new Error(`unsupported country: ${country}`);
  return weightKg * rate;
};
// a new country adds one entry, edits no logic
```

- **In the guru catalog:** the **Switch Statements** smell.
  → **Replace Conditional with Polymorphism**; escalate to **Strategy** (interchangeable algorithms) or
  **State** (behavior keyed on internal state) only when the branches are genuinely open-ended behaviors.
  <https://refactoring.guru/smells/switch-statements> · <https://refactoring.guru/design-patterns/strategy>
- **TS reality:** OCP rarely wants "one class per case". When the variation is a value (a rate, a label), a
  `Record` is the whole fix. When it's real *logic*, prefer a `Record<Key, Fn>` (a registry of handler
  functions). **Important distinction:** an *exhaustive `switch` over a discriminated union* is **not** the
  Switch Statements smell — it's idiomatic TS, and the `assertNever` default makes adding a variant a
  compile error (good OCP). The smell is a switch over an *open* string/type code that silently accepts
  unknowns. Escalate to a Strategy class family only when each variant is a genuinely different algorithm
  with its own state.
- **Python form:** a `dict` for value variation, a decorator-registry for logic; see
  `pythonic-idioms.md`.

## L — Liskov Substitution

**A subtype must be usable anywhere its base type is, with no surprises.**

- **Tell:** a subclass overrides a method to `throw`/no-op, narrows the inputs it accepts or widens what it
  returns, or callers start branching on the concrete type to stay safe.

Violation — `Square` breaks callers that set width and height independently. Treat this as the canonical
*contrived* demo: its real lesson is "inheritance encoded an is-a that isn't behaviorally true":

```typescript
class Rectangle {
  constructor(protected width: number, protected height: number) {}
  setWidth(w: number): void { this.width = w; }
  setHeight(h: number): void { this.height = h; }
  area(): number { return this.width * this.height; }
}

class Square extends Rectangle {
  setWidth(w: number): void { this.width = w; this.height = w; } // surprise — mutates the other dimension
  setHeight(h: number): void { this.width = h; this.height = h; }
}

function growAndCheck(rectangle: Rectangle): void {
  rectangle.setWidth(5);
  rectangle.setHeight(4);
  console.assert(rectangle.area() === 20); // holds for Rectangle, fails for Square (area === 16)
}
```

Idiomatic fix — drop the inheritance and model the closed set as a **discriminated union of `readonly`
value objects**, so the mutating setter that caused the violation can't be written:

```typescript
type Shape =
  | { readonly kind: "rect"; readonly width: number; readonly height: number }
  | { readonly kind: "square"; readonly side: number };

const area = (shape: Shape): number =>
  shape.kind === "rect" ? shape.width * shape.height : shape.side ** 2;
```

(The Java-shaped fix — a `Shape` interface with a `Rectangle` and `Square` class each implementing
`area()` — also works, but for a closed variant set the union is lighter and its exhaustiveness is
compiler-checked.)

- **In the guru catalog:** the **Refused Bequest** smell (a subclass that doesn't want its inheritance).
  → **Replace Inheritance with Delegation**, or restructure so the base contract is one every subtype can
  honor. <https://refactoring.guru/smells/refused-bequest>
- **TS reality:** substitutability is **structural** — a value fits a shape if it has the members, no
  nominal base needed. For a **closed** set of variants, a discriminated union removes the fragile base
  class entirely; reserve a real subclass for an **open** set you don't control. When you *do* subclass,
  the test is concrete: every test green for the base must stay green with the subtype substituted in.
- **Python form:** a `Protocol` + `@dataclass(frozen=True)` value objects; see `pythonic-idioms.md`.

## I — Interface Segregation

**Don't force a client to depend on methods it doesn't use.**

- **Tell:** a fat interface whose implementers stub out half its methods (`eat(): void {}`), or a client
  that imports a broad type but touches one method of it.

Violation — a `Worker` interface forces `RobotWorker` to implement a meaningless `eat()`:

```typescript
interface Worker {
  work(): void;
  eat(): void;
}

class RobotWorker implements Worker {
  work(): void { /* ... */ }
  eat(): void { /* forced stub — robots don't eat */ }
}
```

Idiomatic fix — type the *client* against a **narrow structural shape**; no `implements`, no declared
inheritance:

```typescript
type Workable = { work(): void };

const runShift = (workers: Workable[]): void => {
  for (const worker of workers) worker.work();
};
// any object with a work() method qualifies — a robot never has to mention eat()
```

- **In the guru catalog:** no single-named smell, but it shows up *as* **Refused Bequest** at the interface
  level and drives **Large Class** on the interface side. → **Extract Interface** — carve the fat type into
  role-specific ones. <https://refactoring.guru/refactoring/techniques>
- **TS reality:** structural typing gives you much of ISP for free — a function declares it needs only a
  `{ work(): void }` shape and any object with `work()` qualifies. The idiomatic ISP move is to type
  parameters against **narrow role shapes** (`Readable`, `Closeable`) rather than one fat interface. The
  anti-pattern to avoid is a wide `interface` full of methods every implementer must satisfy — the fat
  interface, reincarnated.
- **Python form:** narrow `typing.Protocol`s per role; see `pythonic-idioms.md`.

## D — Dependency Inversion

**High-level policy depends on abstractions, not on low-level detail; both depend on the abstraction.**

- **Tell:** business logic reaches out and constructs a concrete dependency itself, so you can't swap the
  provider or test the policy without the real thing.

Violation — the notification policy hard-wires `EmailClient`:

```typescript
async function notifyUser(message: string): Promise<void> {
  const notifier = new EmailClient(); // concretion baked in — can't swap or fake
  await notifier.send(message);
}
```

Idiomatic fix — the abstraction is a **structural shape** (the one method policy calls); pass the
collaborator in as a parameter (or read it off the request `ctx`). Providers need no `implements`:

```typescript
type Notifier = { send(message: string): Promise<void> };

const notifyUser = (notifier: Notifier, message: string): Promise<void> =>
  notifier.send(message);

// EmailClient just has a send() method — no base class. (This example is invented.)
// A { send: async () => {} } stub drops straight in for tests — that testability is the payoff.
```

- **In the guru catalog:** presents as **Inappropriate Intimacy** / tight coupling at a module seam; the
  cure is the *goal* behind several patterns rather than one named pattern.
  → **dependency injection** (pass the collaborator in), depend on a structural shape; **Abstract Factory**
  only when you must create *families* of related collaborators.
  <https://refactoring.guru/design-patterns/abstract-factory>
- **TS reality:** DIP in TS is usually just **pass the dependency into the function** typed as a narrow
  shape — no DI framework, no base class. In an RPC backend, a request **`ctx` object is often the injection
  seam**: handlers read their clients off `ctx`, so a test can build a `ctx` with fakes — whether a given test
  may is `helm:test-policy`'s call. If your "inversion" adds a container before there's even a second
  implementation, that's YAGNI.
- **Python form:** pass the dependency in, annotate the parameter with a `Protocol`; see
  `pythonic-idioms.md`.

---

## Quick map — SOLID → smell → first move

| Principle | Presents as (guru smell) | Reach for first (TS) | Escalate to a pattern only if… |
|-----------|--------------------------|-----------------|-------------------------------|
| **SRP** | Large Class · Divergent Change | Extract Function / split the module (class only if it holds state) | (rarely a pattern) |
| **OCP** | Switch Statements | `Record` for values; `Record<Key, Fn>` or discriminated union for logic | …branches are open-ended *behaviors* → **Strategy** / **State** |
| **LSP** | Refused Bequest | discriminated union (closed set) or composition; drop the fragile subclass | (structural fix, not a pattern) |
| **ISP** | fat interface / Refused Bequest | type the client against a narrow structural shape | (rarely a pattern) |
| **DIP** | Inappropriate Intimacy / tight coupling | pass the dependency in (a parameter, or a request context where the framework has one), typed as a shape | …you must build *families* of collaborators → **Abstract Factory** |

> Cross-checks before you commit any of these: run the **YAGNI** guardrail (is a smaller move enough?) and
> the **idiom check** — `typescript-idioms.md` for TypeScript, `pythonic-idioms.md` for Python
> (Python) — does this want a class, or a function / union / structural type? (From `SKILL.md` step 3.)
