<!--
  Meta-template for a design-pattern catalog leaf.
  Copy to references/patterns/<name>.md and fill in. Keep entries in OUR OWN words with OUR OWN
  illustrative examples — link the refactoring.guru page for the full treatment rather than
  copying it. Every leaf keeps this same shape so the catalog stays consistent as it grows.
-->

# <Pattern Name>

- **Family:** <Creational | Structural | Behavioral>
- **Canonical reference:** <https://refactoring.guru/design-patterns/...>  (fetch live for full detail)

## Intent

(One or two sentences, in your own words — what problem it solves and how.)

## When to apply

(The concrete situation that justifies it. Tie it to a smell / SOLID violation the diagnosis would name.)

## When NOT to apply (YAGNI)

(The over-engineering trap for this pattern — when a smaller move or a language idiom is the right call
instead. This section is mandatory; a pattern without a "don't" is a footgun.)

## Idiom note (TS-first)

(How this collapses — or doesn't — in idiomatic TypeScript: a function, a `Record<Key, Fn>`, a
discriminated union, a structural type, a closure, a higher-order function, etc. Say plainly when the
class-based GoF form is *not* what TS wants. Add a one-line Python note — function / `Protocol` /
dict — where the Python shape differs.)

## Example (before → after)

(Mandatory: a **real, concrete code example** — not pseudocode or UML — in the target language. Default to
**TypeScript** by default; use Python for a Python-specific pattern. Ground the shape on
refactoring.guru's per-language code example for this pattern (`/design-patterns/<name>/<language>`), then
write it as our own illustrative code; never paste the site's example. Show the smell before and the fix
after.)

```typescript
// before — <the smell>
...

// after — <the fix>
...
```

## Confused with

(Quick disambiguation from neighboring patterns — Facade / Decorator / Proxy / Bridge / Strategy, etc.)
