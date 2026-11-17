# TypeScript idioms — the GoF-in-TS guardrail

Use this in **step 3 (Route)**, right after a design pattern becomes a candidate, when the target is
TypeScript. The Python peer, `pythonic-idioms.md`, is the same guardrail for Python code.

The GoF catalog was written for languages where the **class is the only unit of composition**. TypeScript
is not one of those languages: it has first-class functions, closures, **structural typing**,
**discriminated unions**, generics, object literals, `readonly`/`as const`, generators, and — where a
project uses them — schema libraries that infer types. A large fraction of the classic patterns
**collapse into a smaller idiom**.
Translating a Java class hierarchy literally into TS adds ceremony with no benefit — which *is itself a
smell* (Speculative Generality; a class used only as a namespace).

The question to answer before applying a pattern: **does this code actually want the class-based form, or
the language idiom?** Reach for a `class` only when you genuinely need what classes give you:

- an **instance with identity and encapsulated mutable state** that lives across calls, or
- a **`extends Error`** subclass (the one place TS idiom *is* a class), or
- a library whose API hands you or expects class instances.

**Function-first codebases.** Many TypeScript codebases are built from modules of functions rather than
classes, and some are built around classes (a DI framework, a UI library's class components). Read which
one the target is before choosing. In a function-first codebase, a "service" is a **module of exported
functions**, not a class instance; dependency injection is a **parameter or a context object passed
in**, not a constructor + container; expected failures are a **typed result or the framework's own
error type**, not an exception-class hierarchy; and data shapes come from **the types a schema library
or data layer infers**, where the project has one, not hand-written value classes. There, "apply an OOP
pattern" usually means *compose functions and model data with unions*, and a class hierarchy is the
exception that needs justifying. In a class-based codebase, follow its grain — the collapse below still
applies inside it, but don't fight the framework.

## Common collapses

| GoF pattern | Usual TS idiom | Keep the class form when… |
|------|------|------|
| **Strategy** | a function value; pick from a `Record<Key, Fn>` | strategies carry mutable state, or a large family shares structure |
| **Factory Method** | a factory function; `Record` dispatch on a tag | creation is genuinely polymorphic across a class hierarchy |
| **Abstract Factory** | a function returning an object of functions | you build *families* of related class instances |
| **Singleton** | a module-level `const` (ES modules are singletons) or a memoized getter | almost never — inject via a parameter or context object instead |
| **Command** | a closure, or a `{ type, payload }` object + handler map | you need queue/undo/serialize of requests |
| **Decorator (GoF)** | a higher-order function wrapping another | wrapping a stateful instance while preserving a rich interface |
| **Template Method** | a function taking hook callbacks | subclasses share substantial state + structure |
| **Iterator** | a generator (`function*`) / built-in iterables | a reusable traversal object is passed around |
| **Observer** | an array of callbacks, `EventTarget`, or a typed emitter | decoupled many-to-many fan-out is a core concern |
| **Adapter** | a module of pure mapper functions (see `patterns/adapter.md`) | several consumers must share one Target interface |
| **State** | a **discriminated union** + a transition function (reducer) | each state owns rich behavior *and* its own private data |
| **Builder** | an options object / `Partial<T>` + defaults | assembly is truly multi-step with interdependent optional parts |
| **Visitor** | a discriminated union + exhaustive `switch` (`assertNever`) | you must add operations over a *class* hierarchy you don't own |

## The distinctively-TS moves (no direct Python analog)

These are where TS design diverges most from both Java-OOP and Python — reach for them first.

- **Discriminated unions over inheritance.** For a *closed* set of variants, a tagged union plus an
  exhaustive `switch` gives polymorphism the compiler *checks*. This is the TS replacement for a whole
  class hierarchy, and it makes "did I handle every case?" a build error, not a runtime bug.
- **Structural typing gives ISP/DIP nearly for free.** A function that declares it needs `{ pay(cents:
  number): Promise<void> }` accepts *any* object with that method — no `implements`, no nominal base. Type
  parameters against **narrow shapes**, not fat interfaces.
- **`Result`-style returns for expected failures.** Model an outcome that can fail as a union
  (`{ ok: true; value: T } | { ok: false; error: E }`) or the framework's own error type; reserve `throw`
  for truly exceptional paths. This keeps the failure in the type, where callers must handle it.
- **One source of truth for shapes.** If the project uses a schema library, define the schema, infer
  the type from it, and parse at the boundary. A hand-rolled validation class duplicates what the schema
  already enforces.
- **Branded types for Primitive Obsession.** `type UserId = string & { readonly __brand: 'UserId' }` stops a
  raw `string` standing in for a domain id — no wrapper class needed.
- **`readonly` / `as const` for value objects.** Immutable object literals beat a frozen class; the
  mutating setter that causes most Liskov violations simply can't be written.

## Worked example (invented) — Strategy collapses to a `Record` of functions

```typescript
// over-engineered — GoF Strategy imported literally into TS:
// an interface + three classes to choose how a discount is computed.
interface DiscountStrategy {
  compute(priceMinor: number): number;
}
class FlatDiscount implements DiscountStrategy {
  compute(): number {
    return 250;
  }
}
class PercentDiscount implements DiscountStrategy {
  compute(priceMinor: number): number {
    return Math.floor((priceMinor * 2) / 100);
  }
}

// idiomatic — strategies are just functions, selected from a Record.
type DiscountPlan = "flat" | "percent";
const DISCOUNT_STRATEGIES: Record<DiscountPlan, (priceMinor: number) => number> = {
  flat: () => 250,
  percent: (priceMinor) => Math.floor((priceMinor * 2) / 100),
};

const discountFor = (plan: DiscountPlan, priceMinor: number): number =>
  DISCOUNT_STRATEGIES[plan](priceMinor);
```

Same Open/Closed win (add a plan by adding one entry — no existing code edited), a fraction of the code, and
trivially testable. The `Record` key being a union type means a missing plan is a *compile* error. The
interface + three classes would only earn their place if a strategy needed its own mutable state.

## Worked example — discriminated union over a class hierarchy

```typescript
// A closed set of shapes. No base class, no `implements` — one union + one exhaustive switch.
type Shape =
  | { kind: "circle"; radius: number }
  | { kind: "rect"; width: number; height: number };

const assertNever = (value: never): never => {
  throw new Error(`unhandled shape: ${JSON.stringify(value)}`);
};

const area = (shape: Shape): number => {
  switch (shape.kind) {
    case "circle":
      return Math.PI * shape.radius ** 2;
    case "rect":
      return shape.width * shape.height;
    default:
      return assertNever(shape); // add a variant → this line fails to compile until handled
  }
};
```

Adding a `triangle` variant makes `area` fail to type-check until you handle it — the compiler enforces
the "handle every case" contract a class hierarchy leaves to discipline. Prefer this whenever the set of
variants is closed and known; reach for a class hierarchy only when the set is *open* (third parties add
variants you can't enumerate).

## Async hygiene — a TS-specific correctness smell

Run the linter's no-floating-promises rule as an **error** where it has one. A `Promise` that is neither `await`ed nor
explicitly handled is a bug (silent unhandled rejection, lost ordering). When refactoring, don't let an
extracted async helper's promise dangle — `await` it, `return` it, or `void` it deliberately. This has no
Python analog and is easy to reintroduce while reshaping call sites.

## When a class really is the right call in TS

Be fair — don't collapse a genuine class. Use one for an **entity with identity and a mutable lifecycle**
you mutate across calls, for a **custom error** (`class NotFoundError extends Error`), or when a library
hands you / expects instances. Outside those, in a function-first codebase, prefer functions, unions
and inferred shapes.

> When in doubt, `WebFetch` the pattern's refactoring.guru **TypeScript** code example
> (`https://refactoring.guru/design-patterns/typescript`) and read its *Relations / Applicability*
> sections — they often say outright when a lighter approach suffices. Read for structure; write our own.
