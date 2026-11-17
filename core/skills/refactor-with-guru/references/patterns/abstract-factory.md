# Abstract Factory

- **Family:** Creational
- **Canonical reference:** <https://refactoring.guru/design-patterns/abstract-factory>  (fetch live for full detail)

## Intent

Create whole **families of related objects** without naming their concrete types, so an entire variant
swaps at runtime as one consistent set. The factory exposes one create-method per product in the family;
each concrete factory returns products that match by construction — you can't accidentally mix a product
from one variant with a product from another.

## When to apply

You have several products that must **vary together and stay mutually consistent** — swapping the variant
has to swap the whole set at once. A canonical case (invented, for illustration) is **per-variant builders
that must all target the same backend** — e.g. per-SQL-dialect statement builders (`select`, `insert`,
`upsert`) where a Postgres select must never pair with a SQLite insert, or per-theme widget sets (light /
dark / high-contrast). OCP win: add a dialect by adding one factory, no client edits. DIP win: callers depend on the factory
type, never on a concrete builder.

## When NOT to apply (YAGNI)

- **One family, or one variant.** Every new product must be added to *every* factory — the structure is
  pure overhead until a 2nd variant actually exists. Ship the concrete builders directly and lift the
  factory in when the second variant lands.
- **Products that aren't really related.** If they don't need to stay consistent as a set, you want a
  per-product factory function (Factory Method), not a family. Don't build the factory hierarchy
  speculatively "in case we add a dialect."

## Idiom note (TS-first)

Collapse the factory to an **object of closures** — `type SqlBuilderFactory = { select(...): SqlText;
insert(...): SqlText }` — and register the variants in a **`Record<Variant, SqlBuilderFactory>`**
lookup. Structural typing means the concrete factories need no `implements` and no `AbstractFactory` base
class: an object literal that matches the shape *is* a factory. The `ConcreteFactory` subclass hierarchy
from the GoF diagram is ceremony TS doesn't want. Python note: same shape with a `Protocol` for the
factory type and a plain `dict[Variant, Factory]` in place of the `Record`.

## Example (invented, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — GoF class form: an AbstractFactory interface, a ConcreteFactory subclass per dialect,
//          and a switch that news up the right one. Lots of ceremony for a lookup.
interface SqlBuilderFactory {
  select(spec: SelectSpec): SqlText;
  insert(spec: InsertSpec): SqlText;
}

class PostgresFactory implements SqlBuilderFactory {
  select(spec: SelectSpec): SqlText { return new PostgresSelect(spec); }
  insert(spec: InsertSpec): SqlText { return new PostgresInsert(spec); }
}

class SqliteFactory implements SqlBuilderFactory {
  select(spec: SelectSpec): SqlText { return new SqliteSelect(spec); }
  insert(spec: InsertSpec): SqlText { return new SqliteInsert(spec); }
}

function factoryFor(dialect: SqlDialect): SqlBuilderFactory {
  switch (dialect) {
    case "postgres": return new PostgresFactory();
    case "sqlite":   return new SqliteFactory();
  }
}

// after — idiomatic collapse: the factory is a structural type, each variant is an object of
//         closures, and one Record does the dispatch. select + insert can't drift across dialects.
type SqlBuilderFactory = {
  select(spec: SelectSpec): SqlText;
  insert(spec: InsertSpec): SqlText;
};

const postgresFactory: SqlBuilderFactory = {
  select: (spec) => toPostgresSelect(spec),
  insert: (spec) => toPostgresInsert(spec),
};

const sqliteFactory: SqlBuilderFactory = {
  select: (spec) => toSqliteSelect(spec),
  insert: (spec) => toSqliteInsert(spec),
};

const SQL_FACTORIES: Record<SqlDialect, SqlBuilderFactory> = {
  postgres: postgresFactory,
  sqlite: sqliteFactory,
};

// one lookup picks the whole family for the configured dialect.
const factory = SQL_FACTORIES[dialect];
```

## Confused with

- **Factory Method** — creates *one* product through a subclass/function override; Abstract Factory
  creates a *family* and is usually assembled from several Factory Methods. Step up from one product to a
  set that must stay consistent.
- **Builder** — assembles a single complex object step by step and returns it at the end; Abstract
  Factory returns ready-made products immediately and cares about cross-product consistency, not
  construction order.
- **Prototype** — can *back* the create-methods (clone a pre-built instance instead of `new`); orthogonal
  to Abstract Factory and often combined with it.
- **Facade** — simplifies access to a whole subsystem; an Abstract Factory can look facade-like, but its
  job is producing matched families, not hiding a subsystem behind one entry point.
