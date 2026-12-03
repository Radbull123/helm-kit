// A module's board: what its address offers, and the tasks it asks the API for.
import type { TaskListQuery } from '../api/resources';
import { withoutFilter, type CountedRequests } from '../lists/facets';
import type { AddressSpec, Chosen } from '../lists/listAddress';

export const BOARD_COLUMNS = ['pending', 'in_progress', 'blocked', 'done'] as const;
export type BoardStatus = (typeof BOARD_COLUMNS)[number];
export type TaskSort = NonNullable<TaskListQuery['sort']>;
export const TASK_SORTS = ['priority', 'created', '-created', 'id', '-id'] as const satisfies readonly TaskSort[];
const DEFAULT_TASK_SORT = 'priority';
const SWITCH_ON = '1';
export const BOARD_ADDRESS = {
  status: { kind: 'choice', values: BOARD_COLUMNS, fallback: '' },
  iteration: { kind: 'name' },
  retired: { kind: 'switch', on: SWITCH_ON },
  sort: { kind: 'choice', values: TASK_SORTS, fallback: DEFAULT_TASK_SORT },
} as const satisfies AddressSpec;
export type BoardChosen = Chosen<typeof BOARD_ADDRESS>;

export type BoardFacet = 'iteration';
export const BOARD_FACETS: readonly BoardFacet[] = ['iteration'];

export function boardParams(module: string, chosen: BoardChosen): CountedRequests<TaskListQuery, BoardFacet> {
  const rows: TaskListQuery = {
    module,
    status: chosen.status === '' ? undefined : [chosen.status],
    iteration: chosen.iteration || undefined,
    retired: chosen.retired ? undefined : false,
    sort: chosen.sort,
  };
  // The iteration chips list every iteration the retired switch lets through, whatever status or iteration is chosen.
  return { rows, facets: { iteration: withoutFilter(rows, 'status', 'iteration') } };
}
