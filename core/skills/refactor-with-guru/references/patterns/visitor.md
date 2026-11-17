# Visitor

- **Family:** Behavioral
- **Canonical reference:** <https://refactoring.guru/design-patterns/visitor>  (fetch live for full detail)

## Intent

Add new operations over an existing object hierarchy without modifying the classes in it (Open/Closed).
Each `Element` exposes `accept(visitor)`, which calls back `visitor.visitX(this)`; the two virtual calls —
one on the element's concrete type, one on the visitor's — are **double dispatch**, letting the right
operation meet the right element type without a manual type check.

## When to apply

You have a stable set of element types but a *growing* set of operations over them, and those operations
keep getting bolted onto the element classes — the smell is a hierarchy whose classes accrete unrelated
methods (`serialize`, `estimateCost`, `render`, `validate`…) that don't belong to their core
responsibility, or a `switch (node.type)` on that hierarchy duplicated across every new feature. Visitor
pulls each operation into its own object, so adding one is a new visitor, not an edit to every element
(SRP for the elements, OCP for the operation set).

## When NOT to apply (YAGNI)

- **Elements change more often than operations.** Visitor optimizes for adding operations; it makes
  adding an *element* expensive — every new element forces a new `visitX` on every existing visitor. If
  the hierarchy grows, you've bought pain.
- **The operation needs an element's private internals.** Visitor sees only what the element exposes;
  giving it access forces leaky public getters that break encapsulation just to feed the visitor.
- **A plain `union + switch` already suffices** (see below) — don't stand up an `accept()`/`Visitor`
  double-dispatch scaffold for a closed set you own.

## Idiom note (TS-first)

For a **closed set of variants you own**, skip double dispatch: model the hierarchy as a
**discriminated union** with a `kind` tag and write each operation as **one function with an exhaustive
`switch (node.kind)`**. The class-Visitor's "one `visitX` per element" becomes one `case` per variant, and
an `assertNever(node)` in the `default` makes the compiler flag any unhandled variant — the type-safe
equivalent of "remember to update all the visitors." One function per operation, added without touching
the element types.

Keep the **class-based Visitor** when the hierarchy is a **real class hierarchy you don't own or can't
tag** (a third-party AST, an SDK node tree) — there you can't add a `kind` field, so `accept()` +
`visitX` is the only way to recover type-specific dispatch. Use a `Visitor<R>` generic when operations
return a value rather than mutating an accumulator.

The Python shape is the same split: a tagged union collapses to `match node: case ...` (or an
`if node.kind == ...` chain), while a hierarchy you don't own keeps `accept()` + `visit_x` methods,
optionally typed with a `Visitor` `Protocol`.

## Example (invented, TypeScript, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — double dispatch over a hierarchy WE own: an accept()/visitX scaffold just to
//          total the areas of a small, closed set of shapes. Adding one shape type means a
//          new visitX on every visitor; the machinery earns nothing here.
interface Shape {
  accept<R>(visitor: ShapeVisitor<R>): R;
}
interface ShapeVisitor<R> {
  visitCircle(shape: Circle): R;
  visitRect(shape: Rect): R;
  visitTriangle(shape: Triangle): R;
}
class Circle implements Shape {
  constructor(readonly radius: number) {}
  accept<R>(v: ShapeVisitor<R>): R { return v.visitCircle(this); }
}
class Rect implements Shape {
  constructor(readonly width: number, readonly height: number) {}
  accept<R>(v: ShapeVisitor<R>): R { return v.visitRect(this); }
}
class Triangle implements Shape {
  constructor(readonly base: number, readonly height: number) {}
  accept<R>(v: ShapeVisitor<R>): R { return v.visitTriangle(this); }
}
class AreaVisitor implements ShapeVisitor<number> {
  visitCircle(shape: Circle): number { return Math.PI * shape.radius ** 2; }
  visitRect(shape: Rect): number { return shape.width * shape.height; }
  visitTriangle(shape: Triangle): number { return (shape.base * shape.height) / 2; }
}

// after — a discriminated union + one exhaustive switch. assertNever flags any variant
//          a future edit forgets to handle; each new operation is just another function.
type Shape =
  | { kind: "circle"; radius: number }
  | { kind: "rect"; width: number; height: number }
  | { kind: "triangle"; base: number; height: number };

const assertNever = (value: never): never => {
  throw new Error(`Unhandled shape: ${JSON.stringify(value)}`);
};

const area = (shape: Shape): number => {
  switch (shape.kind) {
    case "circle":
      return Math.PI * shape.radius ** 2;
    case "rect":
      return shape.width * shape.height;
    case "triangle":
      return (shape.base * shape.height) / 2;
    default:
      return assertNever(shape);
  }
};

const totalArea = (shapes: Shape[]): number =>
  shapes.reduce((sum, shape) => sum + area(shape), 0);
```

## Confused with

- **Composite** — structures objects into a part-whole tree; Visitor is the operation you run *over*
  such a tree. They pair: a visitor walks a Composite.
- **Iterator** — traverses a collection sequentially without exposing its shape; Visitor dispatches on
  each element's *concrete type*. Pair them to run a type-specific operation over a heterogeneous
  structure (iterate to reach nodes, visit to act on each).
