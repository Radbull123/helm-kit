# Strategy

- **Family:** Behavioral
- **Canonical reference:** <https://refactoring.guru/design-patterns/strategy>  (fetch live for full detail)

## Intent

Capture a family of interchangeable algorithms behind one common interface so they become swappable
at runtime. The *Context* holds a reference to one *Strategy* and delegates to it, blind to which
concrete algorithm is plugged in — so you vary *how* something is done without conditionals branching
on a type, and without an inheritance hierarchy on the Context.

## When to apply

You have one operation done several interchangeable ways, and the choice is made at runtime (per
request, per user, per config). The smell it cures is a **fat conditional that switches on a "kind"**
and whose branches keep growing — a `switch (exportFormat)` / `if (roundingMode === …)` block that
every new variant edits (OCP violation), or a Context class that grew subclasses only to vary one step.
Strategy isolates each algorithm so a new one is a new entry, not an edit to existing code.

## When NOT to apply (YAGNI)

The set is **small and stable and won't change at runtime** → a plain `switch` (or a `Record` literal)
is clearer than an interface plus a class per branch. Don't stand up a Strategy hierarchy speculatively
for "we might add more later" — two fixed branches are an `if`, not a pattern. And if the algorithms
are mutually aware and drive transitions between each other, that's **State**, not Strategy.

## Idiom note (TS-first)

**The canonical TS collapse:** a Strategy is a one-method interface, and a one-method interface in TS
is just a **function type** — `type Rounding = (value: number, step: number) => number`. The family of concrete
strategy classes becomes a **`Record<Key, Strategy>` dispatch table** keyed by a string-literal union,
and "selection" is a table lookup (`TABLE[key]`). First-class functions replace the entire hierarchy:
no `Strategy` interface, no `*Strategy` classes, no `Context` object with a `setStrategy` setter.

Keep strategy **classes** only when a strategy carries its own **state/config** (constructor params it
holds between calls) or bundles **several related methods** — then it's a real object, not a lone
function, and the class earns its keep. In Python it is the same shape: a `dict[Key,
Callable]` dispatch table over a bare `def` family, reserving a `Protocol` + classes for the
stateful/multi-method case.

## Example (invented, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — a one-method Strategy interface, three near-empty classes, and a Context that
//          holds one and delegates via a setter. All ceremony; none of them carry state.
interface RoundingStrategy {
  round(value: number, step: number): number;
}
class FloorRounding implements RoundingStrategy {
  round(value: number, step: number): number { return Math.floor(value / step) * step; }
}
class CeilRounding implements RoundingStrategy {
  round(value: number, step: number): number { return Math.ceil(value / step) * step; }
}
class NearestRounding implements RoundingStrategy {
  round(value: number, step: number): number { return Math.round(value / step) * step; }
}
class ValueRounder {
  constructor(private strategy: RoundingStrategy) {}
  setStrategy(strategy: RoundingStrategy): void { this.strategy = strategy; }
  apply(value: number, step: number): number {
    return this.strategy.round(value, step);
  }
}

// after — the one-method interface becomes a function type; the three classes become
//         entries in a Record dispatch table keyed by a union. No Context, no setStrategy.
type RoundingMode = "floor" | "ceil" | "nearest";
type Rounding = (value: number, step: number) => number;

const ROUNDING: Record<RoundingMode, Rounding> = {
  floor: (value, step) => Math.floor(value / step) * step,
  ceil: (value, step) => Math.ceil(value / step) * step,
  nearest: (value, step) => Math.round(value / step) * step,
};

const roundValue = (
  mode: RoundingMode,
  value: number,
  step: number,
): number => ROUNDING[mode](value, step);
```

## Confused with

- **State** — structurally identical (a Context delegating to a swappable object via composition), but
  the intent differs: State's states are **mutually aware** and drive the Context's transitions
  (a finite-state machine); Strategy's algorithms are **independent and Context-blind**, swapped from
  outside.
- **Bridge** — larger-scale, designed up front to split an abstraction from its implementation along
  two dimensions; Strategy is a single algorithm slot swapped at runtime.
- **Command** — objectifies a *whole request* (receiver + args) so it can be queued, logged, or undone;
  Strategy encapsulates only *how one step is computed* and never defers or reverses it.
- **Decorator** — changes an object's **skin** (wraps to add behavior around the same interface,
  composably); Strategy changes its **guts** (swaps the algorithm inside).
