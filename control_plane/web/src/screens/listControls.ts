// What a list's sort headers link to and what its foot says when rows are held back (pages.py:125-129, 285-286 at 5ae3cfa).
import type { SortDirection } from '../components/looks';

export type SortState = { readonly sort: string; readonly direction: string };
export type SortChange<Column extends string = string> = { readonly sort: Column; readonly dir: SortDirection };

/** A click sorts a new column ascending, and flips the column already sorted: today's flipped_direction. */
export function nextSort<Column extends string>(current: SortState, column: Column): SortChange<Column> {
  return { sort: column, dir: column === current.sort && current.direction === 'asc' ? 'desc' : 'asc' };
}

/** The arrow a column's header shows: its direction while the list is sorted by it, none otherwise. */
export function sortedDirection(view: SortState, column: string): SortDirection | undefined {
  if (column !== view.sort) return undefined;
  return view.direction === 'desc' ? 'desc' : 'asc';
}

/** "Showing 200 of 250" when the list holds rows back; nothing when every matched row is shown. */
export function heldBackLine(shown: number, matched: number): string | null {
  return matched > shown ? `Showing ${shown} of ${matched}` : null;
}
