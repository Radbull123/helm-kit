# Factory Method

- **Family:** Creational
- **Canonical reference:** <https://refactoring.guru/design-patterns/factory-method>  (fetch live for full detail)

## Intent

Give code a single seam for deciding *which* concrete Product to instantiate, so callers depend on
the Product interface and never on a concrete constructor. GoF does this with a `Creator` hierarchy
whose `factoryMethod()` subclasses override; the point is that `new SomethingConcrete()` stops being
sprinkled through the calling code.

## When to apply

Construction of a Product is duplicated or branches on a type tag scattered across the code — a
`switch (kind)` / `if (format === …)` that news up a concrete class inline, repeated in every place
that needs one. That's an **OCP violation**: adding a variant means editing every call site. Route
construction through one factory keyed by the tag and the callers stop caring which concrete class
comes back. Watch for the *shotgun-surgery* / *duplicated-construction* smell as the trigger.

## When NOT to apply (YAGNI)

- One Product type, or construction that's stable → plain `new` or a config object. A factory that
  only ever returns one thing is pure ceremony.
- Don't stand up the abstract-`Creator` class hierarchy in TS just to pick between two products — the
  lookup collapses to a function (below). The GoF subclass form earns its keep only when the creator
  *also* carries substantial shared logic that each variant genuinely overrides (that's edging into
  Template Method territory).

## Idiom note (TS-first)

The GoF `Creator` hierarchy is almost always overkill in TypeScript. It collapses to one of:

- a **factory function** `(kind: Kind) => Product`;
- a **discriminated union + `switch`**, made exhaustive with a `never` default so a new variant is a
  compile error until handled;
- a **`Record<Kind, () => Product>`** lookup — the whole closed set of variants declared in one place,
  and a missing key is a compile error.

Structural typing means the Products need no explicit `implements`. Note the common conflation: a
"simple/static factory" that just dispatches on a parameter is **not** true Factory Method (which is
subclass override) — but in idiomatic TS the simple form is usually what you actually want.
In Python it is the same shape: a module-level function or a `dict[Kind, Callable[[], Product]]`,
not an abstract base class.

## Example (invented, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — GoF Creator hierarchy: an abstract creator per export format, each a whole class
//          whose only job is to `new` one concrete Exporter. The caller STILL has to pick the
//          creator, so the type-tag branch just moved — it didn't disappear. Adding a format
//          means a new class + editing the branch (OCP violation, shotgun surgery).
interface Exporter {
  export(rows: Row[]): Buffer;
}
class CsvExporter implements Exporter { export(rows: Row[]): Buffer { /* … */ } }
class XlsxExporter implements Exporter { export(rows: Row[]): Buffer { /* … */ } }

abstract class ExportCreator {
  abstract createExporter(): Exporter;
  run(rows: Row[]): Buffer {
    return this.createExporter().export(rows);
  }
}
class CsvExportCreator extends ExportCreator {
  createExporter(): Exporter { return new CsvExporter(); }
}
class XlsxExportCreator extends ExportCreator {
  createExporter(): Exporter { return new XlsxExporter(); }
}

const creator = format === "csv" ? new CsvExportCreator() : new XlsxExportCreator();
const bytes = creator.run(rows);

// after — the creator hierarchy collapses to a Record<Format, () => Exporter> lookup. The closed
//         set of formats lives in one place; a missing key is a compile error; the caller depends
//         only on the Exporter interface. New format = one line in EXPORTERS.
type ExportFormat = "csv" | "xlsx";

const EXPORTERS: Record<ExportFormat, () => Exporter> = {
  csv: () => new CsvExporter(),
  xlsx: () => new XlsxExporter(),
};

const makeExporter = (format: ExportFormat): Exporter => EXPORTERS[format]();

const bytes = makeExporter(format).export(rows);
```

## Confused with

- **Abstract Factory** — creates a whole *family* of related products through several create-methods;
  Factory Method makes *one* product through a single method. An Abstract Factory is often built out
  of several Factory Methods.
- **Template Method** — Factory Method is frequently the object-creation *step* inside a Template
  Method (the `run()` above); Template Method is the surrounding algorithm, not the construction.
- **Strategy** — swaps an interchangeable *algorithm/behavior*, not the *construction* of a product.
  In TS both collapse to a function or `Record`, so they look identical; the difference is intent —
  *which object to build* vs *which behavior to run*.
- **Simple / static factory** — a dispatch-on-a-parameter helper with no subclass override; commonly
  called "Factory Method" but strictly it isn't. It's the idiomatic-TS collapse shown above.
