# Iterator

- **Family:** Behavioral
- **Canonical reference:** <https://refactoring.guru/design-patterns/iterator>  (fetch live for full detail)

## Intent

Traverse the elements of a collection sequentially without exposing its underlying representation
(array, tree, linked list, paged remote source). The traversal cursor — position, direction, laziness —
lives in a separate iterator object, so the collection stays free of walk bookkeeping and several walks
can run over it independently.

## When to apply

The collection's internal structure is non-trivial (a Composite tree, a paginated SDK response, a
generated sequence) and callers keep reaching into that structure to walk it. Pulling the walk into an
iterator is an SRP win: the aggregate stops owning traversal state, and the same client loop works over
any structure that exposes the iterator contract. It also lets one collection support several traversal
orders without swelling its own interface (OCP).

## When NOT to apply (YAGNI)

Flat, in-memory collections where an array plus `for...of`, `.map`, `.filter`, or spread already do the
job. Building an explicit `Iterator` class over a `T[]` just re-implements what the language gives you
for free — it's pure ceremony. Reach for the pattern only when representation is hidden or traversal is
genuinely custom (tree order, lazy/infinite, streamed pages).

## Idiom note (TS-first)

Almost never hand-roll `hasNext()`/`next()`. Make the class iterable by implementing the built-in
**`[Symbol.iterator]()`**, and implement that method as a **generator** (`*[Symbol.iterator]()` /
`function*`, `yield`): the runtime builds the `{ value, done }` state machine, pause/resume, and laziness
for you — no manual cursor, no `IteratorResult` construction. The class then works with `for...of`,
spread, and destructuring. Types: annotate the collection as `Iterable<T>`, a returned iterator as
`IterableIterator<T>`, and a generator as `Generator<T>`. The Python shape is the same: write a
generator function (`def … : yield`) or a `__iter__` that yields, not a class with `__next__` plumbing.

## Example (invented, TypeScript, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — a hand-rolled Iterator class re-implementing the {value, done} state machine
//          the language already provides: manual cursor, manual done-flag, boilerplate.
class ItemIterator {
  private index = 0;
  constructor(private readonly items: Item[]) {}

  hasNext(): boolean {
    return this.index < this.items.length;
  }

  next(): Item {
    return this.items[this.index++];
  }
}

const iterator = new ItemIterator(activeItems);
while (iterator.hasNext()) {
  process(iterator.next());
}

// after — a generator collapses the whole cursor into `yield`; the collection is `for...of`-able,
//         and the walk (here: only active items) reads as ordinary control flow.
function* activeItemWalk(items: Item[]): Generator<Item> {
  for (const item of items) {
    if (item.isActive) yield item;
  }
}

for (const item of activeItemWalk(allItems)) {
  process(item);
}
```

## Confused with

- **Composite** — Iterator is the natural way to *walk* a Composite tree; Composite is the tree
  structure, Iterator is the traversal over it. They pair rather than compete.
- **Visitor** — both visit every element, but Visitor dispatches a different operation per node *type*
  across a heterogeneous hierarchy; Iterator just yields elements and leaves the operation to the caller.
  Use Visitor when the work varies by node kind, Iterator when it doesn't.
