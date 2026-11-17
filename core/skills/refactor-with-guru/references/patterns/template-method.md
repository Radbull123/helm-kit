# Template Method

- **Family:** Behavioral
- **Canonical reference:** <https://refactoring.guru/design-patterns/template-method>  (fetch live for full detail)

## Intent

Define the skeleton of an algorithm once — the fixed sequence of steps and their ordering — in a base
class, and let subclasses fill in specific steps without changing the overall structure. The public
template method calls the steps in order: concrete base steps, `abstract` required steps subclasses MUST
supply, and optional `hook` steps with default bodies subclasses MAY override.

## When to apply

Several routines share the same overall shape but differ in a few steps — the classic smell is
**duplicated skeletons**: two or three functions that are 80% identical control flow with a handful of
lines that vary. Hoisting the invariant sequence into one place (DRY) and exposing only the varying steps
keeps the ordering authoritative in a single spot. OCP win: add a new variant by supplying the differing
steps, never by editing the skeleton.

## When NOT to apply (YAGNI)

- **Only one implementation.** A skeleton with a single filler is just a function with extra ceremony —
  inline it.
- **Steps must vary at runtime.** Template Method binds the variation at compile time via inheritance. If
  you need to pick or swap a step per call / per config, that's **Strategy** (composition + runtime swap),
  not a subclass.
- **Deep hierarchies risk LSP.** Each override must honor the base's contract (pre/postconditions of that
  step). A tall `extends` chain where subclasses quietly change what a step promises is a Liskov
  violation waiting to happen — prefer callbacks or composition before the third level.

## Idiom note (TS-first)

The idiomatic-TS form is usually a **higher-order function that takes the varying steps as hook
callbacks** rather than an abstract-class hierarchy — `printTable(columns, rows, { formatRow, separator, footer? })`.
The HOF owns the fixed sequence; each caller passes the steps that differ, and optional hooks are just
optional properties (`footer?`). No `extends`, no `protected`, and it composes far better — steps
are ordinary values you can build, share, and test in isolation. Keep the **abstract class** only when the
variants share substantial mutable state or protected helpers, or model a genuine is-a hierarchy — then the
inheritance is carrying its weight. The Python form is the same choice: a function taking step
callbacks (or a small `Protocol` of steps) versus an ABC with `abstractmethod` steps.

## Example (invented, before → after)

```typescript
// This example is invented. It is not drawn from any real codebase.
// before — a CLI prints tables two ways, plain text and Markdown. Both share one skeleton
//          (header -> separator -> rows -> optional footer), expressed as an abstract class +
//          overridden steps. The skeleton is fine, but with only per-format step differences
//          the `extends` hierarchy is pure ceremony.
abstract class TablePrinter {
  print(columns: string[], rows: string[][]): string {
    const lines = [this.formatRow(columns), this.separator(columns)];
    for (const row of rows) lines.push(this.formatRow(row));
    const footer = this.footer(rows); // hook, default none
    if (footer) lines.push(footer);
    return lines.join("\n");
  }
  protected abstract formatRow(cells: string[]): string;
  protected abstract separator(columns: string[]): string;
  protected footer(_rows: string[][]): string | undefined {
    return undefined;
  }
}

class PlainTablePrinter extends TablePrinter {
  protected formatRow(cells: string[]) { return cells.join("  "); }
  protected separator(columns: string[]) { return columns.map((c) => "-".repeat(c.length)).join("  "); }
}
class MarkdownTablePrinter extends TablePrinter {
  protected formatRow(cells: string[]) { return `| ${cells.join(" | ")} |`; }
  protected separator(columns: string[]) { return `|${columns.map(() => "---").join("|")}|`; }
  protected footer(rows: string[][]) { return `\n_${rows.length} rows_`; }
}

// after — the skeleton collapses to one higher-order function; each format is a set of
//         step callbacks. No hierarchy; the optional hook is just an optional property.
type TableSteps = {
  formatRow: (cells: string[]) => string;
  separator: (columns: string[]) => string;
  footer?: (rows: string[][]) => string;
};

function printTable(columns: string[], rows: string[][], steps: TableSteps): string {
  const lines = [steps.formatRow(columns), steps.separator(columns)];
  for (const row of rows) lines.push(steps.formatRow(row));
  const footer = steps.footer?.(rows);
  if (footer) lines.push(footer);
  return lines.join("\n");
}

const plainSteps: TableSteps = {
  formatRow: (cells) => cells.join("  "),
  separator: (columns) => columns.map((c) => "-".repeat(c.length)).join("  "),
};
const markdownSteps: TableSteps = {
  formatRow: (cells) => `| ${cells.join(" | ")} |`,
  separator: (columns) => `|${columns.map(() => "---").join("|")}|`,
  footer: (rows) => `\n_${rows.length} rows_`,
};
```

## Confused with

- **Strategy** — solves the same "vary an algorithm" goal, but by **composition + runtime swap** (you
  hold an interchangeable object/function and can replace it per call). Template Method uses
  **inheritance** and binds the variation at compile time. The HOF-with-callbacks collapse above is
  effectively Strategy applied to each step — which is exactly why it's the better default when the class
  brings no shared state.
- **Factory Method** — a *specialization* of Template Method: it's the case where the varying step a
  subclass fills in is specifically "create the object this algorithm operates on."
