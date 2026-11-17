# Flyweight

- **Family:** Structural
- **Canonical reference:** <https://refactoring.guru/design-patterns/flyweight>  (fetch live for full detail)

## Intent

Fit a large number of similar objects into RAM by **sharing** the part of their state that is common
and immutable. Split each object's state in two: *intrinsic* state (shared, immutable — the same across
many objects) is held once in a shared instance; *extrinsic* state (varies per use) is passed in at call
time and never stored. Apply only under **real memory pressure** with a massive object count.

## When to apply

You have thousands-plus of objects, each duplicating an identical, heavy, immutable sub-object, and RAM
(or construction cost) is a measured problem. The smell is **duplicated per-instance state** — every row /
node / event carrying its own copy of something that is byte-for-byte the same as its neighbours'. Pulling
the shared part into one cached instance collapses N copies to one. This is a memory optimisation first and
a design pattern second — the justification is a profiler reading, not "it feels cleaner".

## When NOT to apply (YAGNI)

- **No memory problem → skip.** If the object count is small or the shared part is cheap, the pattern is
  pure cost: you've added a cache, a key function, and a split-state mental model for nothing.
- **It trades CPU for RAM.** Rehydrating / re-associating extrinsic state on every call costs cycles;
  only worth it when RAM (or expensive construction) is the actual bottleneck.
- The intrinsic/extrinsic split **confuses newcomers** — an object that no longer holds all its own state
  reads oddly. Don't inflict that unless the memory win pays for it.

## Idiom note (TS-first)

The GoF `FlyweightFactory` class collapses to a **`Map<string, T>` cache behind a memoized factory
function**: `cache.get(key) ?? (cache.set(key, make(key)), cache.get(key)!)`. Requirements that carry over
from the pattern:

- **Deterministic key** over the intrinsic state so equal state collapses to one entry — a primitive id,
  or `sort + join` of the fields when the key is composite.
- **`readonly`** on the shared value (or a `Readonly<T>` / frozen object) so callers can't mutate what
  everyone shares.
- **Extrinsic state passed in at call time**, never stashed on the shared instance.

A flyweight *class* buys little in TS unless the shared object actually has behaviour — for plain shared
data, the cache + factory function is the whole pattern. (In Python: the same shape is a module-level
`dict` cache, or just `@functools.cache` / `@functools.lru_cache` on the factory.)

## Example (invented, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — every price row builds its own Intl.NumberFormat. A 50k-row list
//          constructs 50k identical formatters (one per row); Intl.NumberFormat
//          is heavy to build, so the render balloons in both CPU and RAM.
type PriceRow = { valueMinor: number; locale: string };

function renderPrice(row: PriceRow): string {
  const formatter = new Intl.NumberFormat(row.locale, {
    minimumFractionDigits: 2,
  });
  return formatter.format(row.valueMinor / 100);
}

// after — Flyweight: the formatter (intrinsic, immutable) is shared per locale
//         via a memoized factory keyed on the locale tag; the value (extrinsic)
//         is passed in at call time. 50k rows over ~5 locales → 5 formatters.
const formatterCache = new Map<string, Intl.NumberFormat>();

const localeFormatter = (locale: string): Intl.NumberFormat => {
  const cached = formatterCache.get(locale);
  if (cached) return cached;
  const created = new Intl.NumberFormat(locale, { minimumFractionDigits: 2 });
  formatterCache.set(locale, created);
  return created;
};

const renderPrice = (row: PriceRow): string =>
  localeFormatter(row.locale).format(row.valueMinor / 100);
```

## Confused with

- **Singleton** — one single instance of a type, globally. Flyweight is *many* immutable instances, one
  per distinct intrinsic value (5 locale formatters here, not 1). Different goal: Singleton controls
  identity/access; Flyweight controls memory footprint.
- **Facade** — a new simplified interface over a whole subsystem; nothing to do with sharing state or
  memory. A Facade has one instance fronting many objects; a Flyweight cache holds many shared objects.
- **Factory** — the cache-returning creator *resembles* a factory, and is one, but the point isn't
  encapsulating construction — it's returning a **shared** instance on a cache hit instead of a fresh one.
