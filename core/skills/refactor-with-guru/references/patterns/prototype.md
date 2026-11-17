# Prototype

- **Family:** Creational
- **Canonical reference:** <https://refactoring.guru/design-patterns/prototype>  (fetch live for full detail)

## Intent

Create new objects by **cloning an existing instance** rather than constructing from scratch, so the
caller never couples to the concrete class or its construction cost. The object copies itself through a
`clone()` method; an optional **registry** hands out pre-built prototypes by key.

## When to apply

You need many near-identical objects that each start as a copy of a configured original and then diverge
slightly — e.g. (invented, for illustration) documents each seeded from a template, or a settings profile
seeded from the shipped defaults. The smell it fixes is **construction duplicated everywhere** (every call site rebuilds
the same deep default), and coupling to a concrete constructor when the exact class is decided at runtime.
Cloning centralizes "a fresh one that looks like this" behind one seam.

## When NOT to apply (YAGNI)

- If the object is simple or construction is cheap and stable, just call the constructor / build a literal.
  A `clone()` hierarchy to dodge one `new` is pure ceremony.
- In TypeScript you almost never need the pattern's class machinery: `structuredClone` already deep-copies
  arbitrary data, and a factory function already re-applies defaults. Reach for a polymorphic `clone()`
  only when the copy must dispatch on a type you don't know statically.
- Don't hand-roll deep-copy logic per field — that's the bug farm `structuredClone` exists to kill.

## Idiom note (TS-first)

The GoF `clone()`-hierarchy is rarely what TS wants. Pick by copy depth:

- **Deep copy** → `structuredClone(obj)`. Handles nested objects, arrays, `Map`/`Set`, and circular refs.
  Caveat: it drops functions and class identity — the result is plain data, not an instance of the class.
- **Shallow copy** → spread `{ ...obj }` or `Object.assign({}, obj)` (nested refs stay shared).
- **Seeded defaults** → a **factory function** `makeX(overrides?): X` that spreads a `DEFAULTS` constant.
  This replaces both the prototype instance *and* the registry: the module-level default *is* the prototype,
  and named factories *are* the registry.

Only keep an explicit `clone(): this` when copying must be **polymorphic** over a class hierarchy you hold
as a base type. **JS prototypal-inheritance caveat:** the Prototype *pattern* (copy an instance's state)
is not JS's built-in prototype *chain*. `Object.create(obj)` does **not** clone — it makes a new object
whose prototype link is `obj`, so fields resolve through the chain (own vs inherited differ, mutations to
`obj` leak in). Use `structuredClone` / spread for a real copy; don't conflate the two.

The Python shape is the same collapse: `copy.deepcopy(obj)` (deep) or `dataclasses.replace(obj, **overrides)` / a factory over a default, not a `clone()` method hierarchy.

## Example (invented, TypeScript, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — a clone() hierarchy: every report type re-implements deep copy by hand,
//          and the nested sections array is easy to alias by mistake (shared ref bug).
interface ReportPrototype {
  clone(): ReportPrototype;
}

class ReportTemplate implements ReportPrototype {
  constructor(
    public name: string,
    public pageCount: number,
    public sections: ReportSection[],
  ) {}

  clone(): ReportTemplate {
    // manual, per-field deep copy — one forgotten spread and two reports share sections
    return new ReportTemplate(
      this.name,
      this.pageCount,
      this.sections.map((section) => ({ ...section })),
    );
  }
}

// after — the default template IS the prototype; structuredClone does the deep copy,
//         and a factory re-seeds it with per-report overrides. No hierarchy, no aliasing.
const REPORT_TEMPLATE: Report = {
  name: "Standard",
  pageCount: 12,
  sections: [],
};

const makeReport = (overrides: Partial<Report> = {}): Report => ({
  ...structuredClone(REPORT_TEMPLATE),
  ...overrides,
});

const quarterly = makeReport({ name: "Quarterly", pageCount: 18 });
```

## Confused with

- **Factory Method / Abstract Factory** — build a *fresh* object from scratch (dispatch on a kind or a
  family); Prototype builds one by *copying an existing configured instance*.
- **Builder** — assembles a complex object step by step; Prototype skips assembly by duplicating a
  finished one.
- **Memento** — also captures object state, but to *restore* the same object later (undo); Prototype
  captures state to spawn a *new, independent* object.
