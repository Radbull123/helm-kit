# Decorator

- **Family:** Structural
- **Canonical reference:** <https://refactoring.guru/design-patterns/decorator>  (fetch live for full detail)

## Intent

Attach responsibilities to an object **dynamically at runtime** by wrapping it in another object that
shares its interface. The wrapper does its own work before/after delegating to the wrapped object, so
behaviors *stack* (`B(A(concrete))`) without a subclass explosion for every combination. The client
keeps calling the same interface and can't tell whether it holds a plain object or a stack of wrappers.

## When to apply

You need to add cross-cutting behavior — logging, timing, retry, caching, auth, validation — to some
existing operation, and you want it **composable and opt-in per call site** rather than baked into the
operation. The smell it fixes is a subclass explosion (`LoggedRetryingClient`, `LoggedCachingClient`,
`RetryingCachingClient`…) or one method swollen with orthogonal concerns bolted inline (SRP violation).
Decorator lets each concern be its own wrapper and lets callers compose only the ones they need (OCP:
add a new concern without editing the core operation or the other wrappers).

## When NOT to apply (YAGNI)

- Removing a *specific* wrapper from the middle of a live stack is awkward — you rebuild the stack. If
  you only ever need one fixed variant, skip the layering and inline it (or gate it with a flag).
- One concern, one call site → a plain function call or a boolean parameter beats a wrapper class.
- Don't wrap "to future-proof." A single `withRetry(fn)` is fine; a five-deep tower of speculative
  decorators is cost with no payoff.

## Idiom note (TS-first)

Two forms, and in TS the lighter one usually wins:

1. **Higher-order function** — `(fn) => (...args) => { /* before */ const result = fn(...args); /* after */ return result; }`.
   This is the ubiquitous `withX` / middleware idiom (`withRetry`, `withLogging`, Express/RPC
   middleware). Compose by nesting: `withLogging(withRetry(callSdk))`. Preferred for decorating a
   single function.
2. **Decorator class** — a base `class ... implements Component` holding `protected inner: Component`
   and delegating, with concrete subclasses calling `super.op()` around their own work. Reach for this
   only when the wrappers **share state** or the thing being wrapped is a **multi-method object**, not a
   lone function.

> **CAUTION — this is NOT the TS `@decorator` language feature.** TypeScript's `@Injectable()`,
> `@Component()`, `@Input()` etc. are *declaration-time annotations* that attach metadata (via
> `Reflect.metadata` / decorator factories) to classes, methods, and fields. That is a completely
> different mechanism that happens to reuse the word "decorator." The GoF Decorator is a *runtime
> wrapping* pattern with no `@` syntax involved. Same name, unrelated thing — don't conflate them in a
> diagnosis.

Python note: same split — a wrapper function (often `functools.wraps`, the `@wraps`
*function*-decorator idiom) for single callables, or a class implementing the same `Protocol` and
delegating to an injected inner when state/many methods are involved.

## Example (invented, TypeScript, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — retry + logging baked into a decorator CLASS hierarchy. One wrapper per concern
//          is fine, but the class ceremony (interface + base + subclass + super plumbing) is
//          pure overhead for wrapping a single async call.
interface WeatherFetcher {
  fetch(city: string): Promise<Forecast>;
}

class BaseDecorator implements WeatherFetcher {
  constructor(protected inner: WeatherFetcher) {}
  fetch(city: string): Promise<Forecast> {
    return this.inner.fetch(city);
  }
}

class RetryingFetcher extends BaseDecorator {
  async fetch(city: string): Promise<Forecast> {
    for (let attempt = 0; attempt < MAX_ATTEMPTS; attempt++) {
      try {
        return await super.fetch(city);
      } catch (err) {
        if (attempt === MAX_ATTEMPTS - 1) throw err;
      }
    }
    throw new Error("unreachable");
  }
}

class LoggingFetcher extends BaseDecorator {
  async fetch(city: string): Promise<Forecast> {
    logger.info("fetch:start", { city });
    const forecast = await super.fetch(city);
    logger.info("fetch:done", { city });
    return forecast;
  }
}

const fetcher = new LoggingFetcher(new RetryingFetcher(new RawFetcher()));

// after — the same stacking, as composable higher-order functions. Each concern is one wrapper,
//         callers nest only the ones they want, and there's no class scaffolding.
const MAX_ATTEMPTS = 3;
type Fetch = (city: string) => Promise<Forecast>;

const withRetry = (fetch: Fetch): Fetch => async (city) => {
  for (let attempt = 0; attempt < MAX_ATTEMPTS; attempt++) {
    try {
      return await fetch(city);
    } catch (err) {
      if (attempt === MAX_ATTEMPTS - 1) throw err;
    }
  }
  throw new Error("unreachable");
};

const withLogging = (fetch: Fetch): Fetch => async (city) => {
  logger.info("fetch:start", { city });
  const forecast = await fetch(city);
  logger.info("fetch:done", { city });
  return forecast;
};

const fetchForecast = withLogging(withRetry(rawFetch));
```

## Confused with

- **Adapter** — *changes* the interface so an incompatible object fits; Decorator *keeps* the interface
  and adds behavior. Adapter doesn't recurse; Decorator wraps recursively.
- **Proxy** — same interface too, but the Proxy *controls access / manages the subject's lifecycle*
  itself (lazy init, auth, caching a remote); a Decorator *adds behavior the client chose to layer on*.
- **Composite** — aggregates *many* children behind one interface; a Decorator wraps exactly *one*
  child. (Both are recursive, hence the mix-up.)
- **Chain of Responsibility** — same wrapping shape, but a link may *halt* the chain; a Decorator always
  forwards to its inner.
- **TS `@decorators`** — the language annotation feature (metadata at declaration time), unrelated to
  this runtime wrapping pattern. See the CAUTION above.
