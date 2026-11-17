# Observer

- **Family:** Behavioral
- **Canonical reference:** <https://refactoring.guru/design-patterns/observer>  (fetch live for full detail)

## Intent

Define a one-to-many subscription between a *Subject* and its *Observers*: when the subject's state
changes, every registered observer is notified automatically. The subject holds a list of observers and
fans out an `update` (or event) to each, without knowing their concrete types — so you add a new observer
without touching the subject (Open/Closed). Observers → subscribe → Subject; Subject → notify → Observers.

## When to apply

Something changes and an open-ended, runtime-configurable set of parties needs to react — and you want the
producer decoupled from the consumers. Reach for it when the smell is a producer that hard-codes calls to
every consumer it must update (in an invented illustration, a job-progress loop that directly calls the UI writer, the metrics
counter, *and* the logger inline): a single responsibility (produce the event) tangled with N unrelated
side-effects, and every new consumer edits the producer. Observer inverts that — consumers subscribe, the
producer just emits. OCP win: adding a listener never reopens the subject. SRP win: each reaction lives in
its own observer.

## When NOT to apply (YAGNI)

- **One or two fixed listeners that never change** → just call them directly. A subscription registry,
  an `Observer` interface, and `attach`/`detach` plumbing buy nothing over two inline calls.
- **Update storms / cascades** — a `notify` that transitively triggers more state changes and more
  notifies is hard to reason about and can loop; if the fan-out is chatty or cyclic, prefer an explicit
  orchestrating call or a mediator.
- **Leaked subscriptions** — a manual `attach` with no matching `detach` keeps observers (and everything
  they close over) alive forever. If lifetimes are non-obvious, use an idiom that hands back teardown
  (unsubscribe closure / RxJS subscription) rather than hand-rolled registry bookkeeping.

## Idiom note (TS-first)

Rarely hand-rolled in TypeScript. In order of increasing weight:

- **An array of typed callbacks** — `type Listener<E> = (event: E) => void`, a `Set<Listener<E>>`, and a
  `subscribe` that **returns an unsubscribe closure** (`() => listeners.delete(fn)`). The closure beats a
  manual `detach(observer)` — the caller can't forget which observer to remove, and it composes with
  cleanup hooks (`useEffect` return, `AbortSignal`).
- **The platform `EventTarget` / `CustomEvent`** when you're already in DOM/worker territory.
- **A typed emitter** — `mitt`, or a generic `EventEmitter<Events>` keyed by an event-name union — when
  you need several distinct event types on one hub.
- **RxJS `Observable` / `Subject`** for streams: you get composition (`map`/`filter`/`debounce`),
  explicit completion + error channels, and teardown for free — the right tool once events form a
  pipeline rather than a single fan-out.
- **Framework signals** (Solid/Vue `ref`, Angular signals) are fine-grained, auto-tracked observers — the
  framework wires subscribe/notify so you never write it.

Python note: the shape is the same — a `list[Callable[[Event], None]]` (or a `Protocol`
with one `update`) plus `subscribe`/`unsubscribe`; keep the full GoF `Observer` class only when an
observer carries per-instance state or several related handlers.

## Example (invented, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — GoF-shape Observer: an interface + a Subject that maintains a registry
//          with attach/detach/notify. Correct, but heavyweight for our needs, and
//          each observer must remember to detach itself to avoid a leak.
interface ProgressObserver {
  update(event: ProgressEvent): void;
}

class JobProgressSession {
  private readonly observers: ProgressObserver[] = [];

  attach(observer: ProgressObserver): void {
    this.observers.push(observer);
  }

  detach(observer: ProgressObserver): void {
    const index = this.observers.indexOf(observer);
    if (index !== -1) this.observers.splice(index, 1);
  }

  private notify(event: ProgressEvent): void {
    for (const observer of this.observers) observer.update(event);
  }

  emit(event: ProgressEvent): void {
    this.notify(event);
  }
}

// after — collapse to a set of typed callbacks; subscribe hands back an
//         unsubscribe closure, so teardown is caller-proof and composes with
//         cleanup hooks. No interface, no attach/detach, no leak footgun.
type ProgressListener = (event: ProgressEvent) => void;

class JobProgressSession {
  private readonly listeners = new Set<ProgressListener>();

  subscribe(listener: ProgressListener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  emit(event: ProgressEvent): void {
    for (const listener of this.listeners) listener(event);
  }
}

// usage — each consumer subscribes independently; the subject knows none of them.
const stopWritingProgress = session.subscribe(writeProgress);
const stopMetrics = session.subscribe(recordMetric);
// ...later, on job completion:
stopWritingProgress();
stopMetrics();
```

## Confused with

- **Mediator** — routes *bidirectional* many-to-many coordination through a central hub that holds the
  logic; Observer is one-directional broadcast (subject → observers) with no coordination between
  observers.
- **Pub/Sub** — inserts a message *broker* between publishers and subscribers so neither holds a direct
  reference to the other (topics, often cross-process); plain Observer keeps the subject holding its
  observer list directly, in-process.
