# Memento

- **Family:** Behavioral
- **Canonical reference:** <https://refactoring.guru/design-patterns/memento>  (fetch live for full detail)

## Intent

Capture an object's internal state so it can be restored later, **without breaking encapsulation** —
the state is snapshotted and stashed as an opaque token that outside code can hold but not read into.
Backs undo/redo, checkpoints, and rollback.

## When to apply

You need to save-and-restore an object's state — an undo stack, a "revert to last good" checkpoint, a
transactional rollback — and you want the snapshot logic to live *outside* the object's callers so they
can't reach in and mutate the saved state. The smell it answers is a caretaker (a UI controller, a
command handler) that reads and writes an object's private fields directly to remember/rewind them:
that leaks internals and violates encapsulation (and SRP — the caretaker now owns state-management it
shouldn't).

## When NOT to apply (YAGNI)

- **Cheap-to-recompute state** — if you can regenerate the prior state from inputs (re-run the
  derivation, re-query, recompute a total), snapshot nothing; store the inputs.
- **Small / trivial state, or when a plain clone suffices** — a `structuredClone` or a fresh value copy
  is simpler than an Originator/Memento/Caretaker cast (that's the Prototype alternative).
- **Frequent snapshots of large state cost RAM** — cap the history or diff instead of keeping full
  copies; and objects holding sockets/file handles/live connections don't snapshot cleanly.

## Idiom note (TS-first)

The three-class GoF form collapses to **an immutable snapshot object plus a plain array history**. The
snapshot is a `readonly` value type — `type Snapshot = Readonly<{ ... }>` (or a value frozen with
`as const`) — and the caretaker is just a `Snapshot[]`. `Readonly` / `as const` give you the
immutability the opaque-Memento class existed to enforce: a caretaker can hold a snapshot but the type
system forbids mutating it, so encapsulation holds without a narrow "Caretaker-only" interface. Reserve
the interface-narrowing trick (Originator reads full state, Caretaker sees only metadata) for the rare
case where the caretaker must be *truly blind* to the contents. Reach for a generic `Snapshot<TState>`
when several originators reuse the machinery. The Python shape is the same: a frozen
`@dataclass(frozen=True)` (or a `NamedTuple`) snapshot + a `list[Snapshot]`, not three classes.

## Example (invented, TypeScript, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — GoF three-class form: Originator, an opaque Memento class, and a Caretaker.
//          Correct, but heavy for what is really "snapshot a value and push it on a stack".
class NoteMemento {
  constructor(private readonly state: NoteState) {}
  getState(): NoteState {
    return this.state;
  }
}

class NoteEditor {
  private state: NoteState = { title: "", tag: null, body: "" };
  edit(patch: Partial<NoteState>): void {
    this.state = { ...this.state, ...patch };
  }
  save(): NoteMemento {
    return new NoteMemento({ ...this.state });
  }
  restore(memento: NoteMemento): void {
    this.state = memento.getState();
  }
}

class History {
  private mementos: NoteMemento[] = [];
  push(memento: NoteMemento): void {
    this.mementos.push(memento);
  }
  pop(): NoteMemento | undefined {
    return this.mementos.pop();
  }
}

// after — an immutable readonly snapshot + a Snapshot[] history. `Readonly` is what
//         makes the snapshot opaque-by-contract: a holder can't mutate a saved state.
type Snapshot = Readonly<{ title: string; tag: string | null; body: string }>;

class NoteEditor {
  private state: Snapshot = { title: "", tag: null, body: "" };
  private history: Snapshot[] = [];

  edit(patch: Partial<Snapshot>): void {
    this.history.push(this.state); // snapshot before mutating
    this.state = { ...this.state, ...patch };
  }

  undo(): void {
    const previous = this.history.pop();
    if (previous) this.state = previous;
  }
}
```

## Confused with

- **Command** — pairs *with* Memento rather than replacing it: a Command captures the *operation*
  (with an `undo()`), while its Memento captures the *state* to restore. Command-only undo replays an
  inverse action; Memento-only undo restores a saved snapshot. Use Command when the inverse is cheap and
  well-defined, Memento when reconstructing prior state is easier than inverting the operation.
- **Prototype** — a simpler alternative when the object has no external links (no sockets, no
  back-references): just clone it. Reach for Memento once encapsulation of the saved state, or a managed
  history, actually matters.
