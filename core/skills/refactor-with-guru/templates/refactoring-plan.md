<!--
  Refactoring plan template (refactor-with-guru).
  Copy this, fill every section, and write it to:
    <RUN_DIR>/<work_id | slug>/refactoring-plan-<short>.md
  (or the layout the profile's Values names).
  This is a local working artifact — keep its path out of any PR/commit text.
  Delete the parenthetical guidance as you fill each section.
-->

# Refactoring plan — <short title>

- **Target:** <PoC / shipped feature / tech design>
- **Scope:** <file(s) / module / design doc — be specific, with paths>
- **Work id / slug:** <Helm feature id, ticket id, or kebab-slug>
- **Date:** <YYYY-MM-DD>

## 1. Diagnosis (OOP/SOLID first)

(Name the problem in fundamentals *before* naming a fix. Cite file:line evidence.)

- **Responsibilities / cohesion:** <what is this unit doing; is it one thing or many?>
- **Coupling:** <what is coupled to what; is it necessary?>
- **SOLID violation:** <which principle, where, why>
- **Code smell(s):** <family + name, e.g. "Bloater → Long Method"; link the refactoring.guru page>

## 2. Chosen treatment

- **Refactoring / pattern:** <e.g. Extract Method; or Strategy — link the page>
- **Why this one:** <how it resolves the diagnosis above>
- **YAGNI check:** <why this is the smallest fix that works, not gold-plating>
- **Idiom check:** <TypeScript or Python? Does the target want a class or a lighter idiom
  (function / `Record` / discriminated union / structural type; or `Protocol`/dict in Python)? What did you
  pick and why — see `references/typescript-idioms.md` / `pythonic-idioms.md`.>

## 3. Rejected alternatives

(One line each — this is the visible reasoning that keeps the refactor honest.)

- <alternative> — rejected because <why>
- <alternative> — rejected because <why>

## 4. Safety net

- **Status:** <existing suite green / characterization tests needed / design-mode invariants>
- **Tests:** <which tests cover this — decided with `helm:test-policy` (behaviours pinned, layer, how
  many, names); commands to run; for untested code, the characterization tests to write first —
  superpowers:test-driven-development>
- **Invariants (design mode only):** <behavior/contract the redesign must preserve>

## 5. Incremental steps

(Each step is an individually-safe move. Re-run tests after every step.)

1. <move> → verify: <test command> → green
2. <move> → verify: <test command> → green
3. ...

## 6. Before → after

(Short, illustrative — the shape of the change, not the whole diff.)

```text
# before
<snippet>

# after
<snippet>
```

## 7. Verification (fill at the end)

- [ ] Behavior preserved — suite/characterization tests green, intent unchanged
- [ ] Diagnosis resolved — the named smell/violation is gone, not relocated
- [ ] No new smell introduced (no gratuitous abstraction)
- [ ] Deliverable produced: <edited code + this plan / revised design + ADR>
