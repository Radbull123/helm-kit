# Proxy

- **Family:** Structural
- **Canonical reference:** <https://refactoring.guru/design-patterns/proxy>  (fetch live for full detail)

## Intent

Put a stand-in in front of a real object that exposes the **same interface** and controls access to
it — running logic before/after delegating, without the client knowing. The proxy manages the
subject's lifecycle or its calls: **lazy/virtual** init (build the expensive subject only on first
use), **protection** (auth/permission checks), **logging/instrumentation**, and **caching/memoizing**
results. Client → Subject interface → Proxy → RealSubject.

## When to apply

You need a cross-cutting concern wrapped around an existing object *without* changing the object or its
callers. A canonical case (invented, for illustration) is fronting an **SDK/service client** — e.g. wrapping a `StorageClient`
so every call is logged/timed, or so an expensive client is constructed lazily, or so idempotent reads
are cached. SRP win: the concern (logging, caching, access) lives apart from the subject's real work.
OCP win: add or remove the wrapper without touching the client or the callers.

## When NOT to apply (YAGNI)

- No real cross-cutting concern → a plain direct call suffices. Don't wrap "to future-proof."
- If you just want to *add behavior* the caller opts into, that's Decorator; if you want a *simpler*
  surface, that's Facade — reaching for Proxy there is the wrong tool.
- One method, called once → inline the check/log/cache; a whole proxy layer is overhead you then own.

## Idiom note (TS-first)

Two shapes, and they trade off along one axis — **type precision vs. genericity**:

1. **Hand-written proxy class** — `class LoggingStorageClient implements StorageClient`, holding the real
   subject and forwarding each method explicitly. Statically typed to the shared interface, so every
   method keeps its exact signature and the compiler enforces the contract. Right when the concern is
   *per-method* (different log message, only some methods cached) or when you want the type safety. Its
   smell: if the wrapper does the *same* thing to *every* method, you get N identical forwarding
   methods — duplicated boilerplate.
2. **Built-in ES `Proxy` object** — `new Proxy(target, handler)` with `get` / `set` / `apply` / `has`
   **traps** that intercept operations *generically*, one handler covering all members. Ideal for
   uniform cross-cutting interception (log every call, reactivity, validation). Cost: the trap sees
   members as `string | symbol`, so you **lose precise types** — recover them with a generic wrapper
   (`<T extends object>(target: T): T`) and forward faithfully via `Reflect` (`Reflect.get`,
   `Reflect.apply`) so `this`/receiver semantics stay correct.

Rule of thumb: **per-method / typed → hand-written class; uniform-across-all-methods → ES `Proxy` trap.**

*Python note:* Python has no ES-`Proxy` equivalent — the generic form is a `__getattr__`
forwarder on a wrapper class (return a closure that logs then calls `getattr(self._subject, name)`);
the typed form is an explicit class re-dispatching each method, typed against a `Protocol`.

## Example (invented, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — hand-written proxy class: the SAME log-before/log-after is copy-pasted onto every
//          method. Uniform concern, per-method duplication — add a client method, add another wrapper.
class LoggingStorageClient implements StorageClient {
  constructor(private readonly inner: StorageClient, private readonly log: Logger) {}

  async get(key: string): Promise<Blob> {
    this.log.info("storage.get", { key });
    const blob = await this.inner.get(key);
    this.log.info("storage.get:done");
    return blob;
  }
  async put(key: string, blob: Blob): Promise<void> {
    this.log.info("storage.put", { key });
    await this.inner.put(key, blob);
    this.log.info("storage.put:done");
  }
  // ...list, delete — each a verbatim copy of the same wrap
}

// after — one ES `Proxy` trap covers every method generically; a generic <T> + `Reflect` keep the
//         subject's exact type, so callers still see the full `StorageClient` contract.
const withCallLogging = <T extends object>(target: T, log: Logger, label: string): T =>
  new Proxy(target, {
    get(subject, member, receiver) {
      const value = Reflect.get(subject, member, receiver);
      if (typeof value !== "function") return value;
      return (...args: unknown[]) => {
        log.info(`${label}.${String(member)}`, { args });
        const result = Reflect.apply(value, subject, args);
        return Promise.resolve(result).finally(() => log.info(`${label}.${String(member)}:done`));
      };
    },
  });

const storage = withCallLogging(realStorageClient, log, "storage"); // typed as StorageClient
```

## Confused with

- **Adapter** — changes the interface so an incompatible object fits; Proxy keeps the *same* interface
  and controls access.
- **Decorator** — same interface too, but *adds behavior the client opts into* and composes
  recursively; Proxy manages the subject's own lifecycle/access and the client is unaware.
- **Facade** — fronts a *whole subsystem* with a *new, simpler* interface; Proxy stands in for a
  *single* subject on its existing interface.
