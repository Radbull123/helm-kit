// Each list's columns: the heading, the sort key a click asks the API for (none where the list does not sort), and how
// the cell is drawn. A new column is one more entry here.
import type { DecisionListQuery, QuestionListQuery } from '../api/resources';

export const DESCENDING_MARK = '-';
export type SortValue<Key extends string> = Key | `${typeof DESCENDING_MARK}${Key}`;
export type ListCellKind = 'priority' | 'id' | 'title' | 'state' | 'blocks' | 'labels' | 'module' | 'task' | 'question' | 'by' | 'kind' | 'created';
export interface ListColumn<SortKey extends string> {
  readonly heading: string;
  readonly sort: SortKey | null;
  readonly cell: ListCellKind;
}
type AscendingOf<Sort> = Sort extends `${typeof DESCENDING_MARK}${string}` ? never : Sort;
type QuestionSortKey = AscendingOf<NonNullable<QuestionListQuery['sort']>>;
type DecisionSortKey = AscendingOf<NonNullable<DecisionListQuery['sort']>>;

export const QUESTION_COLUMNS = [
  { heading: 'Pri', sort: 'priority', cell: 'priority' }, { heading: 'Id', sort: 'id', cell: 'id' },
  { heading: 'Question', sort: 'title', cell: 'title' }, { heading: 'Status', sort: 'status', cell: 'state' },
  { heading: 'Tags', sort: null, cell: 'labels' },
  { heading: 'Blocks', sort: 'blocking', cell: 'blocks' }, { heading: 'Module', sort: 'module', cell: 'module' },
  { heading: 'Task', sort: 'task', cell: 'task' }, { heading: 'Created', sort: 'created', cell: 'created' },
] as const satisfies readonly ListColumn<QuestionSortKey>[];
export const DECISION_COLUMNS = [
  { heading: 'Id', sort: 'id', cell: 'id' }, { heading: 'Decision', sort: 'title', cell: 'title' },
  { heading: 'Status', sort: 'status', cell: 'state' }, { heading: 'Tags', sort: null, cell: 'labels' },
  { heading: 'By', sort: 'by', cell: 'by' },
  { heading: 'Question', sort: 'question', cell: 'question' }, { heading: 'Created', sort: 'created', cell: 'created' },
] as const satisfies readonly ListColumn<DecisionSortKey>[];
export const SEARCH_COLUMNS = [
  { heading: 'Id', sort: null, cell: 'id' }, { heading: 'Kind', sort: null, cell: 'kind' },
  { heading: 'Status', sort: null, cell: 'state' }, { heading: 'Created', sort: null, cell: 'created' },
  { heading: 'Title', sort: null, cell: 'title' },
] as const satisfies readonly ListColumn<never>[];

/** Every sort a list's columns offer: each key ascending, and descending with the leading minus. */
export function sortValuesOf<Key extends string>(columns: readonly ListColumn<Key>[]): readonly SortValue<Key>[] {
  return columns.flatMap((column) => (column.sort === null ? [] : [column.sort, `${DESCENDING_MARK}${column.sort}` as const]));
}
