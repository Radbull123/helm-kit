---
name: python-code-style
description: "Load this skill BEFORE writing or editing any Python code. Enforces a Python style baseline — PEP 585/604 modern generics, imports at the top, descriptive variable names — by pointing at the shared `code-style` rules and `rules/python.md`. Triggers on any code-writing task in Python: adding functions, classes, tests, helpers, refactors, type-hint changes. Pair with project-specific skills; this is the always-on style baseline."
---

# Python Code Style — the Python trigger leaf of `code-style`

Apply every rule below every time you write or edit Python. This skill is the **Python trigger leaf** of the cross-language `helm:code-style` baseline. It holds no rule bodies of its own: the shared rules (2, 3, 5, 6) live in `../code-style/rules/common/` and the Python-specific rules (1 modern generics, 4 imports-at-top) in `../code-style/rules/python.md` — one canonical home, so they can't drift between the Python and TypeScript stacks. This leaf exists so a Python task loads them automatically. The one-line summary below is usually enough; read the linked file when an edge case appears (legacy version, ambiguous naming, project-specific override, migration question). It has no profile of its own — `helm:code-style`'s profile supplies the stack, the formatter and the project's comment conventions.

## Rules

1. **Modern generics (PEP 585 + PEP 604)** — Use `list[str]`, `dict[str, int]`, `str | None`. Don't import `List`, `Dict`, `Optional`, `Union`, `Tuple`, `Set`, `FrozenSet` from `typing`. → see the *Modern generics* section of `../code-style/rules/python.md` for the full substitution table, what stays in `typing`, Python version constraints, and the "don't sweep" / migration policy.

2. **Descriptive variable names** — Names encode role in the problem domain, not shape. No placeholders (`x`, `tmp`, `data`, `val`, `res`), no clipped tokens (`qty` for quantity, `cfg` for config, `req` for request). Loop variables count. A name + its type should let a reviewer understand the variable without reading surrounding code. → see `../code-style/rules/common/descriptive-names.md` for what stays short, the codebase-abbreviation exception, and the overdue-loans worked example.

3. **Brief, human-readable comments** — Code comments are for the next reader of the file, not the PR reviewer. No ticket refs (`ABC-XXX`, `XYZ-XXX`, `#123`, `Regression for X:`) in source or docstrings — those belong in the PR and commit message. No AI-style narration of internal mechanics. Keep WHY comments to one line, or two when a sentence genuinely needs them. Test docstrings encode the invariant, not the ticket history; what a test is called is `helm:test-policy`'s. A comment must be true — no profile overrides that. → see `../code-style/rules/common/comments-style.md` for what stays, the two-line ceiling, and the timeout-floor worked example.

4. **Imports at the top of the module** — All `import` / `from ... import ...` statements live in the import block at the top of the file, not inside function bodies, methods, classes, or conditionals. The only legitimate exceptions are breaking a real circular import, gating an optional/heavy dependency, or `if TYPE_CHECKING:`. "This symbol is only used by one function" is not a reason to scope the import locally — it hides the module's dependency graph and defeats static-analysis tools. → see the *Imports live at the top of the module* section of `../code-style/rules/python.md` for the legitimate-exception list and the test-import worked example.

5. **Name magic numbers** — Hoist unexplained numeric/string literals in logic (loop bounds, retry counts, size caps, timeouts, thresholds) to a module-level `NAMED_CONSTANT` whose name states what it bounds. `0`/`1`/`-1`/`2` in self-evident arithmetic stay inline. → see `../code-style/rules/common/name-magic-numbers.md`.

6. **Return a named result, not a bare tuple** — Don't return `tuple[X, Y]` whose slots have distinct roles; return a `pydantic.BaseModel` / `@dataclass` / `NamedTuple` (match the module's convention). Same-kind 2-tuples are fine — the smell is role-distinct slots, not arity. → see `../code-style/rules/common/named-result-objects.md`.

<!--
To add a new rule:
  1. Add its section to `../code-style/rules/python.md` (what to do, what not to do, examples, edge cases).
  2. Add a numbered entry above with a one-line summary and a pointer.
  3. Add a self-check line below if the rule needs one.
-->

## Self-check before finishing

Run this pass on the diff before you stop:

- Any `List[`, `Dict[`, `Tuple[`, `Set[`, `Optional[`, `Union[` on lines I touched? → fix per Rule 1.
- Any one-letter or clipped variable that isn't on a "stays short" allowlist? → rename per Rule 2.
- Could a reviewer understand each variable from name + type alone, without reading surrounding code? → if no, rename.
- Is there a comment above a one-line guard explaining what the guard does? → drop the comment; names should carry it.
- Any ticket IDs (e.g. `ABC-123`, `#123`, "Regression for X") in comments or docstrings I touched? → remove per Rule 3; the PR/commit carries them.
- Any comment over two lines, or any comment that reads like prose narrating internal layers/helpers to a reviewer? → compress to a short human-language WHY, or move it to the commit message.
- Any `import` or `from ... import ...` inside a function, method, class, or conditional on lines I touched? → move to the top of the file (Rule 4). If it's a genuine circular-import / optional-dependency / TYPE_CHECKING case, leave a one-line comment naming the reason.
- Any numeric/string literal in logic (loop bound, retry count, cap, threshold) that isn't `0`/`1`/`-1`/`2` in self-evident arithmetic? → hoist to a named constant per Rule 5.
- Any function returning `tuple[X, Y]` with role-distinct slots (one slot ignored on some path)? → replace with a named result per Rule 6.
- Any comment I touched that no longer matches the code above it (wrong reason for a bound, stale mechanism, a branch that doesn't fire)? → fix or delete per Rule 3.

If you violated any rule, fix it before reporting the task as done. Don't ship and apologize.

## Before finishing — a `helm:refactor-with-guru` pass

> *`helm:code-style`'s profile section **Composes with** replaces this section, for Python as for every other language. It may make the pass a required gate, drop it, or fix where it sits in the project's own commit and PR flow.*

Once the self-check above passes, a `helm:refactor-with-guru` pass over the **full working diff** is worth running before the final test run, when the diff adds or changes logic. This skill is where it fires for Python.

- **Run it once over the complete change**, not after every edit. If the guru pass then edits Python, re-run *this skill's* self-check on the touched lines — but don't re-trigger the guru pass in a loop.
- **Floor — skip the handoff** for doc-only, config-only, or purely mechanical diffs (pure renames, import moves, version bumps). Run it whenever the diff adds or changes logic, control flow, functions, or classes.
- **Division of labor:** Rules 5 (magic numbers) and 6 (named result vs. tuple) here are the *mechanical, write-time* catches on every diff. `helm:refactor-with-guru` is the *deeper design lens* over the same refactoring.guru catalog — it owns the smells this skill can't catch mechanically (long method, feature envy, data clumps, duplicated logic, a type-code `if/elif` chain that wants a lookup table). The two are intentionally paired, not redundant.

Stay behavior-preserving and test-gated: re-run tests after any refactor edit. Where the guru pass writes a plan, that skill's **Values** decide where it goes — never beside the code.

## Interaction with other skills

This skill is the Python trigger leaf of the `helm:code-style` baseline — always loaded for Python code-writing tasks; it and `helm:code-style` (the TypeScript rules + the shared-rules home) draw rules 2/3/5/6 from the same `rules/common/` files. Project- or task-specific skills (framework patterns, language-specific lints) compose on top of it; which tests a change needs and how they are named is `helm:test-policy`'s. If a project `CLAUDE.md` or another skill explicitly overrides a rule here (e.g., a legacy codebase pinned to `typing.List`), the project rule wins for that file and you call out the override in your response.

<profile override_path="../code-style/profile.md">
This skill has no profile of its own. It is a trigger for `helm:code-style`, so that skill's
profile is the one that applies — its **Stack**, **Tools**, **Comments**, **Extra rules** and
**Composes with** sections. This skill states the defaults; that file, if it exists, inherits them and may replace
any of them. Read it before you act. Where it speaks about something this skill also covers, it
wins. Where it is silent, this skill still governs. If it names a path that is missing, say so
and use the default rather than guessing.
</profile>
