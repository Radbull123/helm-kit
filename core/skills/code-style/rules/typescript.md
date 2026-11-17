# TypeScript rules — the semantic layer above the formatter

The TypeScript rules. Apply these on top of the common rules (`rules/common/`) whenever you write or edit TypeScript.

## Boundary — what this file does and does not own

**The formatter and linter own the mechanical layer, and they run in-editor + in CI.** Formatting (quote style, indentation, semicolons, import order), unused vars/imports, and unhandled floating promises are enforced by the project's formatter/linter config — **do not re-document or hand-check them here.** If a rule is something the project's format/lint check already catches, it's out of scope for this file.

This file is the **semantic / type-modeling** layer the formatter can't judge — the decisions that need a human's (or the model's) understanding of intent.

**It also does not duplicate design-phase guidance.** The "should this be a class or a lighter idiom, and which pattern?" question belongs to `helm:refactor-with-guru`'s `references/typescript-idioms.md` (design/refactor phase). This file states the *write-time rule*; when a rule needs the deeper design rationale, it links there rather than restating it.

> *Profile section **Stack** adds to rules 3 and 5: it names this project's schema validator, ORM and RPC error type, and what each infers. It does not replace them.*

## Rules

1. **No `any`.** `any` switches the type-checker off for that value and lets errors propagate silently. When you don't know the type, use `unknown` and **narrow** it (a type guard, a schema parse); when you need an escape hatch, use a documented, localized cast — never a blanket `any`. Prefer precise types everywhere else.

2. **Model a closed set of variants as a discriminated union, and handle it exhaustively.** For a fixed set of shapes/states, use a tagged union and a `switch` on the tag with an `assertNever(x: never)` default, so adding a variant becomes a *compile* error until every site handles it. This is the write-time habit; the *why-not-a-class-hierarchy* rationale is in `typescript-idioms.md`.

3. **Derive types from the schema — don't hand-write a parallel type.** The shape has one source of truth: the type the validation library infers from the schema, the row types the ORM infers from a table definition. A hand-written `interface` that mirrors a schema will drift the moment the schema changes. Parse at the boundary; infer the type from the parser.

4. **`readonly` / `as const` for values that shouldn't mutate; branded types for domain ids.** A value object is a `readonly` object literal (or `as const`), not a class with setters — the mutating setter that breaks most invariants then can't be written. For a domain identifier that must not be interchangeable with a raw `string`, use a branded type (`type UserId = string & { readonly __brand: "UserId" }`) — this is the TS answer to Primitive Obsession.

5. **Expected failures are a result, not a `throw`.** Model an outcome that can fail as a discriminated union (`{ ok: true; value: T } | { ok: false; error: E }`) or, at an RPC boundary, the RPC layer's own error type with the right code — reserve `throw` for truly exceptional paths. This keeps the failure in the type where the caller must handle it, and is the TS realization of the common **named-result** rule (`rules/common/named-result-objects.md`).

6. **`type` vs `interface`, deliberately.** Use `type` for unions, aliases, and function/utility types; use `interface` for an object shape that is meant to be extended or `implements`-ed. Don't mix conventions within a module. (If the project docs state a house convention, that wins.)

7. **One named home for a union-tag question asked more than once.** Comparing a tag literal at a single site (`if (result.status === "fail")`) is compile-checked and idiomatic — the literal *is* the type, and a typo is a build error, so this is not the stringly-typed magic a number would be. The rule starts at the **second site**: when two or more places ask the same question of the same union, hoist it into a named type-guard predicate exported beside the union (`export function isCircle(shape: Shape): shape is Circle { return shape.kind === "circle"; }`). The call site then states the *role* of the question (`isCircle(shape)`), the literal exists in exactly one place, and retagging the union is a one-line change instead of a grep. This is the tag-literal sibling of the magic-number rule: numbers get a named `const`, repeated tag questions get a named predicate.

8. **The common rules, in their TS form.**
   - **Magic numbers** → a module-level `const` (see `rules/common/name-magic-numbers.md`).
   - **Named result over a positional pair** → an object type or a discriminated union, never a role-distinct `[X, Y]` tuple (see `rules/common/named-result-objects.md`).
   - **Descriptive names / human comments** apply unchanged — `camelCase`, but the *word* still has to carry the role (`rules/common/descriptive-names.md`, `rules/common/comments-style.md`).

9. **Array methods for pure transforms; `for…of` when the loop does something.** A pure transform (one list in, one value out, no side effects) uses `map`, `filter`, `flatMap`, `some`, `every` or `find` — never `let acc = []` plus `push`. A `for…of` loop is the right tool, and not a smell, when the loop:
   - splits one list into several results in one pass (for example a visible/hidden split: one loop, two arrays — do not turn it into two `filter` passes);
   - awaits in order (an `await` inside `map` starts every call at once);
   - stops early (`break` / `return`);
   - writes to something outside the loop (the database, an audit entry).

   Never `.forEach`. Never an index loop (`for (let i = 0; …)`) unless the body uses the index. There is no blanket "no loops" rule: a loop that matches one of the cases above is correct as written.

## Self-check (TS-specific, on the diff)

- Any `any` on lines I touched that could be `unknown` + a narrow, or a precise type? → fix (Rule 1).
- A `switch` over a string/tag with no `assertNever` default, where the set is closed? → make it exhaustive (Rule 2).
- A hand-written type that mirrors a validation schema or an ORM table? → replace with the inferred type (Rule 3).
- A value object as a mutable class, or a raw `string` standing in for a domain id used in several places? → `readonly`/branded (Rule 4).
- A `throw new Error` for an *expected* failure at a boundary? → a result union / the RPC layer's error type (Rule 5).
- The same union-tag literal compared at two or more sites? → hoist a named type-guard predicate beside the union (Rule 7).
- A `let acc = []` + `push` loop that is a pure transform, a `.forEach`, or an index loop whose index is unused? → array method or `for…of` (Rule 9). A one-pass split, an ordered `await`, an early exit or an outside write stays a `for…of`.
- Plus every common-rule self-check item, in TS form.

> Formatter- and linter-owned items (formatting, unused, floating promises) are **not** on this list — the format/lint check is the gate for those, run before you finish.
