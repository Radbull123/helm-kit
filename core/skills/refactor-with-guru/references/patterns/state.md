# State

- **Family:** Behavioral
- **Canonical reference:** <https://refactoring.guru/design-patterns/state>  (fetch live for full detail)

## Intent

Let an object change its behavior when its internal state changes, so it appears to change class.
The point for refactoring is the second half: it **pulls state-dependent behavior out of one big
conditional** (a `switch (this.status)` repeated in every method) into per-state units, each of which
also decides which state comes next. The result is a finite-state machine where the legal transitions
are explicit rather than smeared across flags.

## When to apply

An object's methods are dominated by the same `if (status === …)` / `switch (this.phase)` ladder, and
new statuses mean editing every one of those ladders (OCP violation, shotgun surgery). The typical
shape is a **multi-step flow with a lifecycle** — in an invented illustration, a file upload (`idle →
uploading → processing → done | failed`), or an order moving through fulfilment — where each step allows
only certain next steps and carries its own data. Making the machine explicit kills the scattered
conditionals and makes "which transitions are legal" reviewable in one place.

## When NOT to apply (YAGNI)

A **few stable states with simple, rarely-changing transitions → an enum/boolean field + a
conditional**. Two or three phases that will not grow do not need a state object or a reducer; a
`status: "open" | "closed"` field read in a couple of guards is clearer than any machine. Reach for
State only once the conditional is duplicated across several methods or the transition rules are hard
to see. Don't spin up five near-empty classes for what is really just data.

## Idiom note (TS-first)

Two idiomatic collapses, chosen by whether a state carries **data** or **behavior**:

- **States are mostly data → a discriminated union of state shapes + a transition reducer
  `(state, event) => state`.** Tag each state with a `kind`, `switch` on it exhaustively, and close
  the `switch` with a `const _exhaustive: never = state` line so the compiler rejects any unhandled
  `(state, event)` pair the moment a new state or event is added. This is the default and it needs no
  classes — the whole transition table sits in one function you can read top to bottom.
- **Each state owns rich behavior + private data → a State class per state.** Keep the GoF form only
  when a state has real methods and invariants of its own (not just a payload), so a union `switch`
  would grow unwieldy. Prefer composition — the context holds the current state object and delegates;
  states may return the next state rather than mutating a back-reference.

In Python: same split — a small `enum` + a dict-dispatched transition function for the
data variant, or a `Protocol`/class per state when behavior is rich.

## Example (invented, TypeScript, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — a State class per state, but each state only carries a bit of data plus a
//          back-reference to the context, and re-implements the same transition plumbing.
//          Rich-behavior machinery for what is really just data: five near-empty classes,
//          and no single place shows the whole transition table.
interface UploadState {
  handle(event: UploadEvent): void;
}

class UploadFlow {
  state: UploadState = new IdleState(this);
  dispatch(event: UploadEvent): void { this.state.handle(event); }
  transitionTo(next: UploadState): void { this.state = next; }
}

class IdleState implements UploadState {
  constructor(private flow: UploadFlow) {}
  handle(event: UploadEvent): void {
    if (event.type === "start") this.flow.transitionTo(new UploadingState(this.flow, event.fileId));
  }
}
class UploadingState implements UploadState {
  constructor(private flow: UploadFlow, private fileId: string) {}
  handle(event: UploadEvent): void {
    if (event.type === "uploaded") this.flow.transitionTo(new ProcessingState(this.flow, event.blobKey));
    if (event.type === "fail") this.flow.transitionTo(new FailedState(this.flow, event.reason));
  }
}
// ...ProcessingState, DoneState, FailedState — three more of the same near-empty shape

// after — states are just data, so model them as a discriminated union and put the whole
//         transition table in one reducer. The `switch` is exhaustive; the `never` line makes
//         the compiler reject any unhandled state the moment a new `kind` is added.
type UploadState =
  | { kind: "idle" }
  | { kind: "uploading"; fileId: string }
  | { kind: "processing"; blobKey: string }
  | { kind: "done"; byteCount: number }
  | { kind: "failed"; reason: string };

type UploadEvent =
  | { type: "start"; fileId: string }
  | { type: "uploaded"; blobKey: string }
  | { type: "processed"; byteCount: number }
  | { type: "fail"; reason: string };

function reduce(state: UploadState, event: UploadEvent): UploadState {
  switch (state.kind) {
    case "idle":
      return event.type === "start" ? { kind: "uploading", fileId: event.fileId } : state;
    case "uploading":
      if (event.type === "uploaded") return { kind: "processing", blobKey: event.blobKey };
      if (event.type === "fail") return { kind: "failed", reason: event.reason };
      return state;
    case "processing":
      if (event.type === "processed") return { kind: "done", byteCount: event.byteCount };
      if (event.type === "fail") return { kind: "failed", reason: event.reason };
      return state;
    case "done":
    case "failed":
      return state; // terminal — no outgoing transitions
    default: {
      const _exhaustive: never = state;
      return _exhaustive;
    }
  }
}
```

## Confused with

- **Strategy** — structurally identical (a context that delegates to a swappable object), different
  intent. Strategy's algorithms are **independent and context-blind**; the client picks one. State's
  states **know about each other and drive the context's transitions** — the machine advances itself.
  Same skeleton, opposite awareness.
- **Command** — objectifies a single operation for deferral/undo/queue; State models *which* behavior
  is active now, not a reified action.
