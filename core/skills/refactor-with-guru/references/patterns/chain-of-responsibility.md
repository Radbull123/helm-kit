# Chain of Responsibility

- **Family:** Behavioral
- **Canonical reference:** <https://refactoring.guru/design-patterns/chain-of-responsibility>  (fetch live for full detail)

## Intent

Pass a request along a chain of handlers; each one either processes it or forwards it to the next.
This decouples the sender from the concrete receiver and lets the set of handlers — and their order —
be configured at runtime rather than baked into a conditional.

## When to apply

You have several independent processing steps that must run in order, where any step may handle the
request or reject it and short-circuit — auth/permission checks, validation guards, rate limits, then
dispatch. The smell it cures is a **long `if/else` (or a god method) that hard-codes both the steps and
their sequence**: SRP is violated (one function owns every check), and OCP is violated (adding or
reordering a check means editing that method). Splitting the steps into a chain lets each own one
concern and lets callers reorder or insert steps without touching the others.

## When NOT to apply (YAGNI)

- **Fixed, short sequence that won't be reconfigured** → a plain `if/else` or a sequential list of calls
  is clearer than a chain. Don't build handler plumbing for two stable checks.
- **A request can fall off the end unhandled.** If no handler matches, the request silently returns
  nothing — a real footgun. Guard it with an explicit terminal handler (a default that always decides),
  and be aware that deep chains are hard to trace when debugging (you can't tell at a glance which link
  answered).

## Idiom note (TS-first)

In TS this is a **middleware pipeline**, not a linked chain of handler classes. Each handler is a
function `(req, next) => Result`; an `Array<Middleware>` is `reduce`/`reduceRight`d into a single
`next()` closure that threads the request through. This is exactly the Express/Koa/RPC middleware
shape (and redux middleware) — the ecosystem already gives you the pattern, so reach for it before
rebuilding the GoF `AbstractHandler` + `setNext` class form. Generics (`Middleware<Req, Res>`) and a
discriminated-union request narrowed per handler keep it type-safe. Keep the class chain only when a
handler carries per-instance state or identity that a closure can't. (In Python: the same
collapse — a `list[Callable[[Req, Callable[[], Res]], Res]]` folded into a `next` closure, rather than a
`Handler` base class with `set_next`.)

## Example (invented, TypeScript, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — GoF linked handler-class chain: AbstractHandler + setNext/handle, wired
//          a.setNext(b). Ceremony per handler, and handle() returns { ok: true } off
//          the end even when NO guard affirmatively approved — a request can fall
//          through unexamined.
type HttpRequest = { userId: string; route: string; body: unknown };
type Result = { ok: boolean; reason?: string };

abstract class Guard {
  private next?: Guard;
  setNext(next: Guard): Guard {
    this.next = next;
    return next;
  }
  handle(req: HttpRequest): Result {
    return this.next ? this.next.handle(req) : { ok: true };
  }
}

class AuthGuard extends Guard {
  handle(req: HttpRequest): Result {
    if (isAdminRoute(req.route) && !isAdmin(req.userId)) return { ok: false, reason: "not an admin" };
    return super.handle(req);
  }
}

class RateLimitGuard extends Guard {
  handle(req: HttpRequest): Result {
    if (!isUnderRateLimit(req.userId)) return { ok: false, reason: "rate limited" };
    return super.handle(req);
  }
}

const chain = new AuthGuard();
chain.setNext(new RateLimitGuard());
const decision = chain.handle(req);

// after — middleware pipeline: each guard is (req, next) => Result; the array is
//         reduced into a next() closure. The terminal fn is an EXPLICIT decision,
//         so nothing falls off the end unhandled — order is data, reorder freely.
type Middleware = (req: HttpRequest, next: () => Result) => Result;

const authGuard: Middleware = (req, next) =>
  isAdminRoute(req.route) && !isAdmin(req.userId) ? { ok: false, reason: "not an admin" } : next();

const rateLimitGuard: Middleware = (req, next) =>
  isUnderRateLimit(req.userId) ? next() : { ok: false, reason: "rate limited" };

const runGuards =
  (guards: Middleware[]) =>
  (req: HttpRequest): Result =>
    guards.reduceRight<() => Result>(
      (next, guard) => () => guard(req, next),
      () => ({ ok: true, reason: "all guards passed" }), // terminal: explicit allow
    )();

const checkRequest = runGuards([authGuard, rateLimitGuard]);
const decision = checkRequest(req);
```

## Confused with

- **Decorator** — structurally similar recursion, but a Decorator *always* forwards and only augments
  the call; it cannot halt. A Chain-of-Responsibility handler is independent and may stop the chain
  (short-circuit) without calling `next`. Different intent: Decorator adds behavior to one object; CoR
  picks which handler answers.
- **Command** — a different axis, and they often combine: CoR handlers are frequently Command objects.
  Command turns a request into a standalone object so it can be queued, logged, deferred, or undone; CoR
  is about routing a request through a sequence of potential handlers. Command objectifies *what to do*;
  CoR decides *who does it*.
