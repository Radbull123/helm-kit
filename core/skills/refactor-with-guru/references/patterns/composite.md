# Composite

- **Family:** Structural
- **Canonical reference:** <https://refactoring.guru/design-patterns/composite>  (fetch live for full detail)

## Intent

Compose objects into a **tree** of part-whole relationships, then treat an individual *leaf* and a
*composite* subtree **uniformly** through one interface. A recursive operation (`total`, `render`,
`collect`) is defined once and aggregates across the whole tree — the caller never branches on "is
this a single thing or a container of things".

## When to apply

You have a genuine part-whole hierarchy and the client keeps asking "is this a leaf or a branch?"
before acting — repeated `instanceof` / `.children ? … : …` checks scattered across call sites (a
type-check smell, and an OCP violation: adding a node kind means editing every check). Composite
folds that branching into one recursive walk. A canonical case (invented, for illustration) is a
**file-system size tree** (a directory total = sum of its children, recursively), or an org chart / nested
menu where every level answers the same operation.

## When NOT to apply (YAGNI)

- **Leaves and containers are too different to share a meaningful interface** → don't bloat the
  `Component` with `add`/`remove` no-ops that throw on a leaf. If the "uniform" interface is mostly
  stubs, the uniformity is fake.
- **The structure is flat or fixed-depth** (a one-level list, a parent + its direct children and no
  deeper) → just use an array and a loop. A tree abstraction for two known levels is pure ceremony.

## Idiom note (TS-first)

For a **pure data tree** — ASTs, JSON, menus, a category rollup — the idiomatic TS form is a
**recursive discriminated union** walked by a recursive `switch` on the tag:

```typescript
type Node = { kind: "leaf"; value: number } | { kind: "branch"; children: Node[] };
```

One recursive function replaces the polymorphic dispatch; the `switch` is exhaustive (a `never` guard
catches an unhandled `kind` at compile time), the nodes stay plain and serializable, and there's no
class hierarchy to maintain. Reach for the **class form** (a `Component` interface + `Leaf` +
`Composite`) only when nodes carry real **behavior**, need **parent back-links**, or rely on
**mutation identity** (add/remove children in place). The Python shape: frozen
`dataclass`es in a union walked by a function, or a `Protocol` when nodes have behavior.

## Example (invented, TypeScript, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — a class hierarchy for a file-system size tree: a Component interface, a Leaf,
//          and a Composite that each implement totalSize(). For a pure data tree this is
//          ceremony — three classes, polymorphic dispatch, mutable children array.
interface FsNode {
  totalSize(): number;
}

class FileNode implements FsNode {
  constructor(private readonly sizeBytes: number) {}
  totalSize(): number {
    return this.sizeBytes;
  }
}

class DirNode implements FsNode {
  private readonly children: FsNode[] = [];
  add(child: FsNode): void {
    this.children.push(child);
  }
  totalSize(): number {
    return this.children.reduce((sum, child) => sum + child.totalSize(), 0);
  }
}

// after — the same tree as a recursive discriminated union, walked by one recursive
//         function switching on `kind`. Exhaustive (the `never` guard), no dispatch,
//         data stays plain and serializable.
type FsNode =
  | { kind: "file"; sizeBytes: number }
  | { kind: "dir"; children: FsNode[] };

const totalSize = (node: FsNode): number => {
  switch (node.kind) {
    case "file":
      return node.sizeBytes;
    case "dir":
      return node.children.reduce((sum, child) => sum + totalSize(child), 0);
    default: {
      const unhandled: never = node;
      return unhandled;
    }
  }
};
```

## Confused with

- **Decorator** — wraps exactly **one** child and adds behavior while keeping its interface; Composite
  aggregates **many** children and its job is the tree, not added behavior.
- **Iterator** — *traverses* an existing Composite (yields its nodes in some order); it doesn't define
  the tree.
- **Visitor** — runs a family of *operations* across a Composite's nodes (double dispatch); Composite
  is the structure those operations walk over.
