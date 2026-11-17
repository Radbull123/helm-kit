---
name: code-style
description: Load BEFORE writing or editing code — the cross-language code-style baseline. Enforces the shared rules every language follows (names encode role not shape, brief human comments, named magic numbers, named result over positional tuple), plus a rule file per language for what a formatter or linter can't check — for TypeScript, no `any`, discriminated unions for closed sets, `readonly`/branded types, types inferred from the schema, a result type over `throw` for expected failures. For Python, load `helm:python-code-style` (the Python leaf, which sources the same shared rules and `rules/python.md`). Triggers on any code-writing task — functions, UI components, API handlers, tests, refactors, type changes. Always-on style baseline.
---

# code-style — cross-language baseline

The always-on write-time style baseline for the project. It has **one shared core** plus a **rule file per language**, so a rule like "names encode role" is written once and can't drift between stacks. It does not know your languages, your formatter or your comment conventions — your profile supplies those.

- **Shared core** (`rules/common/`) — applies to *every* language.
- **Language rules** (`rules/typescript.md`, `rules/python.md`) — the language-specific rules on top of the core.

## Pick your language rules

> *Profile section **Stack** replaces this table. It names the languages this project writes and the rule files each one applies, and may add a language this skill has no file for. The table below is what stands when it is silent.*

| You're writing… | Apply | Loaded by |
|---|---|---|
| **TypeScript** | `rules/common/` **+** `rules/typescript.md` | this skill |
| **Python** | `rules/common/` **+** `rules/python.md` | **load `helm:python-code-style`** — the trigger leaf that makes Python tasks load these same rules |

> *Profile section **Tools** names the formatter and linter, what they own, and the command that runs them; this skill does not know which they are.*

Where the project has a formatter and linter, **they own the mechanical layer** (formatting, quotes, import order, unused names, and checks such as TypeScript's unhandled floating promises) in-editor and in CI — this skill deliberately does *not* re-check those. It covers the semantic/type-modeling layer a formatter can't judge.

## The shared rules (`rules/common/`)

> *Profile section **Comments** replaces the form of rule 2 — how long a comment may run, which ticket references it refuses or allows, how a docstring is laid out. It cannot replace the rule that a comment must be true: a false comment misleads in any project.*

The one-line summary is usually enough; read the file for edge cases and worked examples. Rules 1, 3 and 4 hold in any project; an exception to one is stated where the project keeps its own docs, and called out in your response.

1. **Descriptive names** — names encode the role in the problem domain, not the shape. No placeholders (`x`, `tmp`, `data`), no clipped tokens (`qty`, `cfg`, `req`). A name + its type should be understandable without reading the surrounding code. → `rules/common/descriptive-names.md`
2. **Brief, human-readable comments** — for the next reader of the file, not the PR reviewer. No ticket refs (`ABC-123`, `#123`) or AI-narration in source; WHY not what; one or two lines max; a comment must not misstate its own logic. → `rules/common/comments-style.md`
3. **Name magic numbers** — hoist unexplained literals in logic (bounds, retry counts, caps, thresholds) to a named constant whose name states its role. → `rules/common/name-magic-numbers.md`
4. **Return a named result, not a bare positional tuple** — no role-distinct `tuple[X, Y]` / `[X, Y]`; return a named type (TS: an object type or a discriminated union; Python: `BaseModel`/`dataclass`/`NamedTuple`). → `rules/common/named-result-objects.md`

## The TypeScript rules (`rules/typescript.md`)

> *Profile section **Stack** adds to the schema and failure rules there: it names this project's validator, ORM and RPC error type. It does not replace the rules.*

The semantic layer above the formatter: no `any` (prefer `unknown` + narrow), discriminated unions for closed sets handled exhaustively, derive types from the schema rather than hand-writing parallels, `readonly`/branded types for value objects and domain ids, a result type for expected failures, deliberate `type` vs `interface`. Read the file for the rules and the TS-specific self-check.

Design-phase questions ("should this be a class or a lighter idiom, and which pattern?") are **not** here — they belong to `helm:refactor-with-guru`'s `references/typescript-idioms.md`. This skill states the write-time rule and links there; it doesn't restate the design rationale.

## The Python rules (`rules/python.md`)

Built-in generics (PEP 585 + PEP 604) and imports at the top of the module. They are loaded through `helm:python-code-style`, which holds the Python self-check.

> *Profile section **Extra rules** may only add. It carries project rules for any language here — house conventions, established abbreviations — and cannot replace a rule above.*

## Self-check before finishing (shared rules + TypeScript)

Run this on the diff before you stop (the Python self-check lives in `helm:python-code-style`):

- Could a reviewer understand each variable from name + type alone? Any placeholder/clipped name on lines I touched? → rename (common Rule 1).
- Any ticket IDs (e.g. `ABC-123`, `#123`, or the forms profile **Comments** names) or AI-narration comments in what I touched? Any comment over two lines or one that no longer matches the code? → fix (common Rule 2).
- Any unexplained literal in logic that isn't `0`/`1`/`-1`/`2` in obvious arithmetic? → name it (common Rule 3).
- Any function returning a role-distinct positional pair? → named object / discriminated union (common Rule 4).
- Any `any` that could be `unknown` + narrow or a precise type? A non-exhaustive `switch` over a closed set? A hand-written type mirroring a schema shape? A mutable value object or bare-string domain id? A `throw` for an *expected* failure? → fix per `rules/typescript.md`.

Items the formatter or linter owns (formatting, unused names, floating promises) are **not** on this list — the formatter/linter check is the gate, run before you finish.

If you violated any rule, fix it before reporting done. Don't ship and apologize.

## Before finishing — a `helm:refactor-with-guru` pass

> *Profile section **Composes with** replaces this section. It may make the pass a required gate, drop it, or fix where it sits in the project's own commit and PR flow. The floor below — no pass for doc-only, config-only or purely mechanical diffs — stands when it is silent.*

Once the self-check passes, a `helm:refactor-with-guru` pass over the **full working diff** is worth running before the final test run, when the diff adds or changes logic. The order, when you run it:

```
implement → format/lint → refactor-with-guru pass (apply fixes) → run tests
```

The format/lint step is the check the profile's **Tools** section names. The test run is `helm:test-policy`'s — its profile names the command. How the change then ships (commit, push, PR) is the project's flow, not this skill's.

- **Run it once over the complete change**, not after every edit. If the guru pass edits code, re-run this self-check on the touched lines — don't loop the guru pass.
- **Floor — skip the handoff** for doc-only, config-only, or purely mechanical diffs. Apply it whenever the diff adds or changes logic, control flow, functions, or types.
- **Division of labor:** Rules 3 (magic numbers) and 4 (named result) are the *mechanical, write-time* catches on every diff. `helm:refactor-with-guru` is the *deeper design lens* over the refactoring.guru catalog (long method, feature envy, data clumps, class-vs-idiom). Paired, not redundant.

## Interaction with other skills

This is the baseline — always loaded for code-writing. Project/framework skills compose on top. Which tests a change needs, and how they are named, is `helm:test-policy`'s — decide them there; this skill only styles the code inside them. `helm:python-code-style` is the Python trigger leaf (same common core, `rules/python.md`). `helm:refactor-with-guru` (+ its `typescript-idioms.md`) owns the design/refactor phase. If the project's docs or another skill override a rule here, that wins and you call out the override in your response — except that a comment must still be true.

<profile override_path="profile.md">
This skill states the defaults. That file, if it exists, inherits them and may replace any of
them. Read it before you act. Where it speaks about something this skill also covers, it wins.
Where it is silent, this skill still governs — a profile states differences, not a whole policy,
and an absent section is not an instruction to drop the default. If it names a path that is
missing, say so and use the default rather than guessing.
</profile>
