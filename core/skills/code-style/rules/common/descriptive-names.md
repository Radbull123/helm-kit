# Descriptive variable names

Variable names exist to explain intent in the problem domain. The type annotation explains shape; the name has to explain purpose. Never make a reviewer reverse-engineer what a variable represents. This rule is identical in every language.

## Hard rules

- Never ship code with placeholder names: `x`, `y`, `tmp`, `temp`, `data`, `obj`, `val`, `res`, `ret`, `arr`, `lst`. Same for short suffixes: `_v`, `_o`, `data2`.
- Avoid clipped tokens that lose meaning: `qty` (quantity), `desc` (description), `addr` (address), `cfg` (config), `req` (request), `resp` (response) — unless a clipped form is the codebase-wide established abbreviation; check the file.
- Loop variables are not exempt. `for ln in loans` / `for (const ln of loans)` should use `loan`. Cost = zero, readability win = large.
- Names must answer "of what?": a name plus its type should together let a reader understand the variable without reading any surrounding code.
- Don't trust the type to document. `readings: list[tuple[datetime, float]]` / `readings: [Date, number][]` gives only the shape; `hourlyTemperatures` says what the numbers are and how far apart they were taken.

> *Profile section **Extra rules** may add this project's established abbreviations to the clipped-token exception. It cannot remove a placeholder from the first rule.*

Casing follows the language: `snake_case` in Python, `camelCase` in TypeScript (the formatter enforces the casing; this rule is about the *word*, not the case).

## What stays short

Some idioms are universally understood and the surrounding context names the entities. Keep the *role-carrying* names long, but don't inflate genuine idioms:

- loop index `i` in `for i in range(n)` / `for (let i = 0; i < n; i++)`
- an unused iteration variable → `_`
- the language's own established idioms: Python `self` / `cls`, `except Exception as e`, `for k, v in mapping.items()` (only when the dict is truly generic); TypeScript `e` in `catch (e)`, `[k, v]` in `Object.entries(map)` under the same "truly generic" caveat.

If you're uncertain whether short is OK, use the long form. The cost of being explicit is lower than the cost of ambiguous review threads.

## Worked example — the overdue-loans check

An invented example: a library system that lists overdue books.

```python
# ❌ Before (Python)
def chk(lst: list[Loan], d: date) -> list[str]:
    res = []
    for ln in lst:
        if ln.due < d:
            res.append(ln.book.isbn)
    return res
```

A reader has to open a call site to learn what `chk` checks, what `d` is and what comes back. What the names should have been:

| Old | Better | Why |
|-----|--------|-----|
| `chk` | `overdue_isbns` | Names what the function returns, so the call site reads as a sentence |
| `lst` | `loans` | Says what is in the list |
| `d` | `as_of` | The date the loans are judged against, not just "a date" |
| `ln` | `loan` | Two more characters; no guessing |
| `res` | `isbns` | Names what is collected |

```python
# ✅ After (Python)
def overdue_isbns(loans: list[Loan], as_of: date) -> list[str]:
    isbns = []
    for loan in loans:
        if loan.due < as_of:
            isbns.append(loan.book.isbn)
    return isbns
```

The point is language-neutral — the TypeScript form is the same fix in `camelCase`:

```typescript
// ✅ After (TypeScript)
const overdueIsbns = (loans: Loan[], asOf: Date): string[] =>
  loans.filter((loan) => loan.due < asOf).map((loan) => loan.book.isbn);
```

Same semantics. Reads as English.
