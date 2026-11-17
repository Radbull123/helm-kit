# Builder

- **Family:** Creational
- **Canonical reference:** <https://refactoring.guru/design-patterns/builder>  (fetch live for full detail)

## Intent

Construct a complex object step by step, so the same construction process can yield different
representations. The classic driver is replacing a **telescoping constructor** (a growing list of
positional, mostly-optional params) with something readable. A `Builder` exposes step methods that
accumulate a work-in-progress product; an optional `Director` captures named recipes.

## When to apply

The construction of one object has enough moving parts that the call site is unreadable or
error-prone: many optional fields, positional args you can't tell apart (`new Report(true, false, 30,
null, true)`), steps that must run in a **specific order**, per-step **validation**, or the *same*
inputs producing **several representations** (a preview vs. a full export). These are the "long
parameter list" / "telescoping constructor" smells, and a Builder restores a self-documenting,
one-concern-per-step assembly.

## When NOT to apply (YAGNI)

- **A handful of fields with no ordering or cross-field validation → use an options object.** In TS/JS
  a builder for plain aggregation is pure ceremony; the language already gives you named, optional
  arguments via an object literal.
- Don't add a `Director` until you actually have more than one recurring recipe — until then it's an
  empty indirection layer.
- If the object is trivial, `new Thing(opts)` or a factory function is the right call. Reach for a
  fluent builder only when assembly is genuinely **ordered / validated / multi-representation**.

## Idiom note (TS-first)

Two shapes, and the **options object is the default**:

- **Options object (preferred):** the constructor (or a factory fn) takes one `opts` object and merges
  defaults — `new Report({ ...DEFAULTS, ...opts })` with a `Partial<ReportOptions>` param. Named,
  order-independent, no mutable builder instance, and TS checks the shape for free.
- **Fluent builder (`return this`):** each step mutates a `Partial<T>` and `return this` for chaining,
  ending in `build()`. Worth it only when the extra machinery earns its keep — ordered/validated
  steps, conditional assembly, or multiple `build*()` representations off one accumulator. TS can make
  it safer than GoF ever could: `this`-typed returns for chaining, and **progressively-narrowed return
  types** so a required step is unskippable at compile time (each step returns a type that unlocks the
  next).

In Python: same split — a `@dataclass` / pydantic `BaseModel` with defaults is the
options-object equivalent; keep the fluent class only for ordered/validated assembly.

## Example (invented, TypeScript, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — telescoping constructor: positional, mostly-optional args. Every call site is a
//          guessing game ("what's the third boolean?"), and adding a field shifts every caller.
class SearchQuery {
  constructor(
    public term: string,
    public from?: Date,
    public to?: Date,
    public sort?: "relevance" | "recent",
    public tags?: string[],
    public includeArchived = false,
    public limit = 100,
  ) {}
}
const query = new SearchQuery(term, start, end, undefined, undefined, true, 50);

// after — options object: one named bag merged over defaults. Self-documenting, order-free,
//         and a new field is a one-line default, not a caller-wide edit.
type SearchQueryOptions = {
  term: string;
  from?: Date;
  to?: Date;
  sort?: "relevance" | "recent";
  tags?: string[];
  includeArchived: boolean;
  limit: number;
};
const DEFAULTS = { includeArchived: false, limit: 100 } satisfies Partial<SearchQueryOptions>;

const buildSearchQuery = (
  opts: Omit<SearchQueryOptions, keyof typeof DEFAULTS> & Partial<SearchQueryOptions>,
): SearchQueryOptions => ({ ...DEFAULTS, ...opts });

const query = buildSearchQuery({ term, from: start, to: end, includeArchived: true, limit: 50 });

// reach for a fluent builder ONLY when assembly is ordered/validated/multi-representation —
// e.g. steps that must validate as they go and can emit more than one representation:
class DocumentBuilder {
  private parts: Partial<Document> = {};
  range(from: Date, to: Date): this {
    if (to < from) throw new Error("range end precedes start");
    this.parts.from = from;
    this.parts.to = to;
    return this;
  }
  section(section: DocumentSection): this {
    (this.parts.sections ??= []).push(section);
    return this;
  }
  buildPreview(): Document { return new Document({ ...this.parts, mode: "preview" }); }
  buildExport(): Document { return new Document({ ...this.parts, mode: "export" }); }
}
```

## Confused with

- **Abstract Factory** — returns a ready-made product (and whole families of them) in one call;
  Builder runs a sequence of steps and hands back the product only at `build()`. Use Builder when
  *how* it's assembled matters, Abstract Factory when *which variant* matters.
- **Factory Method** — a single overridable creation step; Builder is multi-step assembly.
- **Composite** — Builder is a common way to *construct* a Composite tree, but Composite is the
  runtime part-whole structure, not the construction process.
- **Options object / `Partial<T>` merge** — not a GoF pattern but the idiom Builder usually collapses
  into; only "graduate" to a real builder when ordering/validation/multi-representation appears.
