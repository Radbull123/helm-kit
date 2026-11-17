# Name magic numbers

A bare numeric (or string) literal sitting in logic forces the next reader to reverse-engineer its meaning. A literal that shows up as a loop bound, a retry count, a size cap, a timeout, or a threshold is almost always a *decision* worth naming. Hoist it to a named constant whose name states what it bounds — the name becomes the documentation. The principle is language-neutral; only the declaration syntax differs.

## Hard rules

- **No unexplained literals in logic.** `range(2, 50)`, `if attempts > 3`, `.slice(0, 100)`, `timeout: 900` — hoist each to a named constant whose name states its role. Stay-inline exceptions: `0`, `1`, `-1`, `2` in self-evident arithmetic/indexing (`i + 1`, `len(x) // 2`, `page * size`), and literals whose meaning is unmistakable at a glance.
- **The name states the role, not the value.** `MAX_KEY_SUFFIX = 50`, `MAX_RETRY_ATTEMPTS = 3`, `PAGE_SIZE = 100` — not `FIFTY` or a vague `LIMIT`.
- **If you annotate the constant, the reason must be the *real* one.** A bound whose comment misstates why it's that value is worse than the bare number (see the comments rule's accuracy clause).

## Per-language form

- **Python:** a module-level constant, `UPPER_SNAKE`: `MAX_KEY_SUFFIX = 50`.
- **TypeScript:** a module-level `const` (`SCREAMING_SNAKE` for a true constant, or `camelCase` where the file's convention prefers it): `const MAX_KEY_SUFFIX = 50;`. For a small closed set of named values, a `const` object with `as const` (or an enum-like `Record`) beats scattered literals.

## Worked example

An invented example.

```python
# ❌ unexplained bound; the comment even justifies it wrong
# candidates only grow, so they hit the length limit first
for suffix in range(2, 50):
    ...

# ✅ named, with a truthful reason (Python)
# Each probe is a DB round-trip; this caps the fan-out. The length limit never fires for normal keys.
MAX_KEY_SUFFIX = 50
for suffix in range(2, MAX_KEY_SUFFIX):
    ...
```

```typescript
// ✅ same fix, TypeScript
// Each probe is a DB round-trip; this caps the fan-out.
const MAX_KEY_SUFFIX = 50;
for (let suffix = 2; suffix < MAX_KEY_SUFFIX; suffix++) {
  ...
}
```

This is the always-on mechanical flag; it pairs with refactoring.guru's *Replace Magic Number with Symbolic Constant*. When the literal is one symptom of a deeper design issue (a cluster of related thresholds, primitive obsession), `helm:refactor-with-guru` carries that angle.
