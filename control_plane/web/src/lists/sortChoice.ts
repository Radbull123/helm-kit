// What a sortable heading's click asks for: its column ascending, flipped when that column is already sorted ascending.
import { DESCENDING_MARK, type SortValue } from './listColumns';

export type SortDirection = 'asc' | 'desc' | '';

export interface SortState<Key extends string> {
  readonly key: Key;
  readonly descending: boolean;
}

export function readSort<Key extends string>(sort: SortValue<Key>): SortState<Key> {
  return sort.startsWith(DESCENDING_MARK)
    ? { key: sort.slice(DESCENDING_MARK.length) as Key, descending: true }
    : { key: sort as Key, descending: false };
}

export function nextSort<Key extends string>(current: SortValue<Key>, column: Key): SortValue<Key> {
  const { key, descending } = readSort(current);
  return key === column && !descending ? `${DESCENDING_MARK}${column}` : column;
}

/** The arrow a heading shows: its column's direction when it is the one sorted, else none. */
export function directionOf<Key extends string>(current: SortValue<Key>, column: Key | null): SortDirection {
  const { key, descending } = readSort(current);
  if (key !== column) return '';
  return descending ? 'desc' : 'asc';
}
