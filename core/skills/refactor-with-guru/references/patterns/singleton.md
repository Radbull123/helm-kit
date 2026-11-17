# Singleton

- **Family:** Creational
- **Canonical reference:** <https://refactoring.guru/design-patterns/singleton>  (fetch live for full detail)

## Intent

Guarantee a class has exactly one instance and give the whole program a single access point to
it. The class itself owns both concerns — it blocks external construction and hands out the one
cached instance on demand.

## When to apply

Genuinely-once resources where a second instance would be wrong, not just wasteful — a process-wide
connection pool, a single config registry, a shared cache client. The honest justification is
*shared identity* (everyone must see the same object), not "I want a global to reach this from
anywhere." If the real driver is the latter, that's the smell, not the fix.

## When NOT to apply (YAGNI)

Almost always. Singleton is widely a design **anti-pattern**, so treat "reach for Singleton" as a
red flag, not a solution:

- **Hidden global state.** Callers depend on the instance implicitly — nothing in a function's
  signature says it touches the singleton — so coupling is invisible and non-local.
- **Violates SRP.** The class does its real job *and* polices its own instantiation/access; two
  reasons to change fused into one.
- **Wrecks testability.** The single cached instance leaks state across tests, and there's no seam
  to substitute a fake — you're stuck monkey-patching the global.
- **Blocks legitimate multiplicity.** The moment you need a second config, a per-tenant lifecycle,
  or a subclass, the hard-coded "one" fights you.

Default to **dependency injection**: construct the one instance at the composition root and pass it
in. You still get one live instance, but callers declare the dependency and tests swap it freely.

## Idiom note (TS-first)

ES modules evaluate **once** and cache their exports, so a module-level `export const db = new Db()`
*is* a singleton — one instance shared by every importer, no ceremony. Prefer this over the
class form for the "one live object" case. Even so, the value it exports should be a plain
constructed object you *could* also inject; keep the class DI-friendly (public constructor, take
collaborators as args) rather than baking access into it.

Only fall back to the GoF class form — `private constructor()` to block external `new` plus a
`static #instance` (a true private field) cached behind a `static get instance()` — when you need
lazy first-touch construction and want the language to enforce "no outside `new`". Even then, prefer
handing that instance out via DI over having consumers call `Singleton.instance` everywhere.

In Python: the same instinct is a **module-level object** (`db = Db()` at import time,
imported where needed) or a DI-provided instance — not a metaclass/`__new__` singleton hack.

## Example (invented, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — GoF Singleton: the class controls its own instantiation and hands out a
//          global access point. Every consumer hard-couples to AppConfig.instance,
//          and tests can't substitute a fake — the one cached instance leaks across them.
class AppConfig {
  static #instance: AppConfig;
  private constructor(readonly maxRetries: number) {}

  static get instance(): AppConfig {
    return (AppConfig.#instance ??= new AppConfig(3));
  }
}

function runJob(job: Job): void {
  if (job.attempt >= AppConfig.instance.maxRetries) throw new Error("retry cap");
  // ...
}

// after — collapse to a module const (ES modules are singletons), and inject it.
//         One live instance, but runJob declares its dependency and tests pass a fake.
export type AppConfig = { readonly maxRetries: number };

export const appConfig: AppConfig = { maxRetries: 3 };

function runJob(job: Job, config: AppConfig = appConfig): void {
  if (job.attempt >= config.maxRetries) throw new Error("retry cap");
  // ...
}
```

## Confused with

- **Facade** — a Facade often *happens* to be a Singleton, but its point is simplifying a subsystem's
  interface, not constraining instance count. Don't make a Facade a Singleton reflexively.
- **Flyweight** — looks similar (shared instances) but deliberately supports *many* objects sharing
  intrinsic state; Singleton permits exactly one. Flyweight is about memory, Singleton about identity.
- **Monostate / module const** — a module-level `const` gives the same "one shared instance" without
  the class policing construction; prefer it, and inject it, rather than the GoF ceremony.
- **Static class / namespace of functions** — if there's no instance state at all, you don't need a
  Singleton (or a class); a module of functions is the honest shape.
