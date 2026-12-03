// A module's board: what its address offers.
import type { TaskListQuery } from '../api/resources';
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
