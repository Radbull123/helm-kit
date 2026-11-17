# Command

- **Family:** Behavioral
- **Canonical reference:** <https://refactoring.guru/design-patterns/command>  (fetch live for full detail)

## Intent

Turn a request into a standalone object that captures everything needed to perform it — the receiver,
the method, and the arguments. Once an operation is an object, you can parameterize code with it, put it
in a queue, log it, delay it, or reverse it, all without the issuer knowing what the operation actually
does. Issuer → Command → Receiver; the Invoker triggers `execute()`, the Receiver holds the real logic.

## When to apply

You need to treat "do this operation" as a value — not just call it. Concretely: an **undo/redo history**,
an operation **queue** or scheduler, a replayable/serializable **audit log** of user actions, or
sending an operation across a boundary (worker, network). The SOLID win is decoupling: the invoker
depends on a uniform `execute()`, so new operations arrive without editing the invoker (OCP), and each
command owns exactly one operation's setup (SRP).

## When NOT to apply (YAGNI)

If there's no undo, no queue, no log, and no remoting — you only want to *invoke behavior* — a command
object is pure ceremony. A direct call or a closure captures the same "operation + its arguments" with
none of the class boilerplate. A `Command` class whose only method is `execute()` and that is
constructed one line before it's run is the smell, not the fix: it's a function wearing a class costume.
Reach for the object form only when you need to *hold* the operation, not merely perform it.

## Idiom note (TS-first)

For simple dispatch, the class hierarchy collapses two ways:

- **A closure** — `() => receiver.turnOn()` — when you just need to defer or pass one operation around.
- **A `{ type, payload }` object routed through a handler map** — the reducer / Redux-action style: a
  **discriminated union on `type`** plus a `Record<Type, (state, payload) => state>` dispatch table,
  `switch`ed exhaustively with an `assertNever` default. This is the idiomatic TS Command for a closed,
serializable set of operations, and it's already how a Redux-style reducer's actions are shaped.

Keep the **class** when a closure genuinely can't do the job: you need `undo()` (a closure can't be
reversed or inspected), a persisted **queue/history** of operations, or **serialization** across a
boundary. Those are the three signals that justify the GoF form. (In Python: same split — a
plain function or a `{ "type": ..., "payload": ... }` dict dispatched through a handler dict for the
simple case; a small class with `execute`/`undo` only when you need reversal or a history stack.)

## Example (invented, TypeScript, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — a Command class per operation for plain dispatch. No undo, no queue, no log:
//          every class is constructed and immediately executed. Class-as-function ceremony,
//          and the invoker's switch grows an arm per new command type anyway.
interface DocCommand {
  execute(): void;
}
class PublishDocCommand implements DocCommand {
  constructor(private readonly store: DocStore, private readonly docId: string) {}
  execute() { this.store.setStatus(this.docId, "published"); }
}
class ArchiveDocCommand implements DocCommand {
  constructor(private readonly store: DocStore, private readonly docId: string) {}
  execute() { this.store.setStatus(this.docId, "archived"); }
}
function onDocAction(kind: string, store: DocStore, docId: string) {
  const command: DocCommand =
    kind === "publish" ? new PublishDocCommand(store, docId)
    : new ArchiveDocCommand(store, docId);
  command.execute();
}

// after — the operations are a discriminated union; a handler map dispatches them.
//         Serializable, exhaustively checked, and new actions are one map entry — no classes.
type DocumentAction =
  | { type: "publish"; docId: string }
  | { type: "archive"; docId: string };

const docActionHandlers: Record<DocumentAction["type"], (store: DocStore, action: DocumentAction) => void> = {
  publish: (store, { docId }) => store.setStatus(docId, "published"),
  archive: (store, { docId }) => store.setStatus(docId, "archived"),
};

function dispatchDocumentAction(store: DocStore, action: DocumentAction): void {
  docActionHandlers[action.type](store, action);
}
```

## Confused with

- **Strategy** — swaps *how* one thing is done (interchangeable algorithms behind one call); Command
  objectifies *which operation to run and when*, for deferral, queueing, or undo. Same "encapsulate a
  callable" shape, opposite purpose.
- **Memento** — the state-snapshot half of undo; Command is the operation half. They pair: the command
  performs the change and stashes a memento so `undo()` can restore it.
