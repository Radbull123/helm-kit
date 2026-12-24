// A record's history as its page draws it: neighbouring steps of one author are one folded row, everything else a row of its own.
import type { ThreadEntry } from '../api/resources';

export interface HistoryRow {
  readonly first: ThreadEntry;
  /** The steps the row folds; none for a row that is its one entry. */
  readonly steps: readonly ThreadEntry[];
}

const STEP = 'step';

export function rowsOf(entries: readonly ThreadEntry[]): readonly HistoryRow[] {
  const rows: { readonly first: ThreadEntry; readonly steps: ThreadEntry[] }[] = [];
  for (const entry of entries) {
    const last = rows.at(-1);
    if (entry.entry_kind === STEP && last !== undefined && last.steps.length > 0 && last.first.author.label === entry.author.label) last.steps.push(entry);
    else rows.push({ first: entry, steps: entry.entry_kind === STEP ? [entry] : [] });
  }
  return rows;
}

/** A change of state from its two sides; one that names no side, as harness wrote it. */
export function changeOf(entry: ThreadEntry): string {
  return [entry.before, entry.after].filter(Boolean).join(' → ').replaceAll('_', ' ') || entry.text;
}

// Harness's own names for what no agent wrote; any other session's label is only a name, so `Agent` stands before it.
const NOT_AGENTS: ReadonlySet<string> = new Set(['harness', 'a commit by hand']);

/** Whether the row says `Agent` before the label. */
export function isAgent(entry: ThreadEntry): boolean {
  return entry.author.kind === 'session' && !NOT_AGENTS.has(entry.author.label);
}
