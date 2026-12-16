// A module's board: what its address offers, the tasks it asks the API for, its columns by status and its toolbar.
import type { LocationQuery } from 'vue-router';
import type { RecordReply, RecordSummary, TaskListQuery } from '../api/resources';
import { labelRow, withoutFilter, type Chip, type ChipRow, type CountedRequests } from '../lists/facets';
import { addressOf, hrefOf, LABEL_FIELD, readChosen, SWITCH_ON, type AddressSpec, type Chosen } from '../lists/listAddress';
import { iterationText, RETIRED_STATUS } from '../lists/recordGroups';
import { boardPath } from '../paths';

export const BOARD_COLUMNS = ['pending', 'in_progress', 'blocked', 'done'] as const;
export type BoardStatus = (typeof BOARD_COLUMNS)[number];
// The four columns and retired; the Status row offers retired only under Show retired.
const BOARD_STATUSES = [...BOARD_COLUMNS, RETIRED_STATUS] as const;
type ShownStatus = (typeof BOARD_STATUSES)[number];
export type TaskSort = NonNullable<TaskListQuery['sort']>;
export const TASK_SORTS = ['priority', 'created', '-created', 'id', '-id'] as const satisfies readonly TaskSort[];
const DEFAULT_TASK_SORT = 'priority';
export const BOARD_ADDRESS = {
  status: { kind: 'choice', values: BOARD_STATUSES, fallback: '' },
  iteration: { kind: 'name' },
  retired: { kind: 'switch', on: SWITCH_ON },
  sort: { kind: 'choice', values: TASK_SORTS, fallback: DEFAULT_TASK_SORT },
  label: LABEL_FIELD,
} as const satisfies AddressSpec;
export type BoardChosen = Chosen<typeof BOARD_ADDRESS>;

export type BoardFacet = 'iteration' | 'label';
export const BOARD_FACETS: readonly BoardFacet[] = ['iteration', 'label'];

export function boardParams(module: string, chosen: BoardChosen): CountedRequests<TaskListQuery, BoardFacet> {
  const rows: TaskListQuery = {
    module,
    status: chosen.status === '' ? undefined : [chosen.status],
    iteration: chosen.iteration || undefined,
    retired: chosen.retired ? undefined : false,
    sort: chosen.sort,
    label: chosen.label || undefined,
  };
  // The iteration chips list every iteration the retired switch lets through, whatever status or iteration is chosen.
  return { rows, facets: { iteration: withoutFilter(rows, 'status', 'iteration'), label: withoutFilter(rows, 'label') } };
}

const ITERATION_ROW = 'Iteration';
const STATUS_ROW = 'Status';
const SORT_ROW = 'Sort';
const SHOW_ROW = 'Show';
const ALL_CHIP = 'all';
const RETIRED_SWITCH = 'Show retired';
// The sort chips in the old board's words: "ticket" is the natural id.
const SORT_CHIPS = [
  ['priority', 'priority'], ['created', 'created ▲'], ['-created', 'created ▼'], ['id', 'ticket ▲'], ['-id', 'ticket ▼'],
] as const satisfies readonly (readonly [TaskSort, string])[];

export interface BoardColumn {
  readonly status: ShownStatus;
  readonly tasks: readonly RecordReply[];
}

function columnsShown(retired: boolean): readonly ShownStatus[] {
  return retired ? BOARD_STATUSES : BOARD_COLUMNS;
}

export function columnsOf(tasks: readonly RecordReply[], retired: boolean): readonly BoardColumn[] {
  return columnsShown(retired).map((status) => ({ status, tasks: tasks.filter((task) => task.status === status) }));
}

export function iterationsOf(tasks: readonly RecordSummary[]): readonly string[] {
  const texts = tasks.map((task) => iterationText(task.fields.iteration)).filter((text): text is string => text !== null && text !== '');
  return [...new Set(texts)].sort();
}

// With the switch off the board offers no retired status, so a chosen one would leave it empty and no chip active.
function withSwitchOff(chosen: BoardChosen): BoardChosen {
  return { ...chosen, retired: false, status: chosen.status === RETIRED_STATUS ? '' : chosen.status };
}

/** The board's choices from its address: a retired status counts only under Show retired, as a hand-typed one may not. */
export function readBoardChosen(query: LocationQuery): BoardChosen {
  const chosen = readChosen(query, BOARD_ADDRESS);
  return chosen.retired ? chosen : withSwitchOff(chosen);
}

export function switchedRetired(chosen: BoardChosen): BoardChosen {
  return chosen.retired ? withSwitchOff(chosen) : { ...chosen, retired: true };
}

// The iterations the tasks let through, and the chosen one even when none of them holds it (only retired tasks may).
function iterationChips(chosen: string, tasks: readonly RecordSummary[]): readonly string[] {
  return [...new Set([...iterationsOf(tasks), ...(chosen === '' ? [] : [chosen])])].sort();
}

// The status chips carry no count, as the old board's did.
export function boardToolbar(module: string, chosen: BoardChosen, facetTasks: readonly RecordSummary[] | undefined,
  labelTasks: readonly RecordSummary[] | undefined): readonly ChipRow[] {
  const chip = (text: string, changed: BoardChosen, active: boolean): Chip =>
    ({ text, href: hrefOf(boardPath(module), addressOf(changed, BOARD_ADDRESS)), active, count: undefined });
  const labels = labelRow(chosen.label, labelTasks, (label) => hrefOf(boardPath(module), addressOf({ ...chosen, label }, BOARD_ADDRESS)));
  return [
    { label: ITERATION_ROW, chips: [chip(ALL_CHIP, { ...chosen, iteration: '' }, chosen.iteration === ''),
      ...iterationChips(chosen.iteration, facetTasks ?? []).map((name) => chip(name, { ...chosen, iteration: name }, chosen.iteration === name))] },
    { label: STATUS_ROW, chips: [chip(ALL_CHIP, { ...chosen, status: '' }, chosen.status === ''),
      ...columnsShown(chosen.retired).map((status) => chip(status.replaceAll('_', ' '), { ...chosen, status }, chosen.status === status))] },
    { label: SORT_ROW, chips: SORT_CHIPS.map(([sort, text]) => chip(text, { ...chosen, sort }, chosen.sort === sort)) },
    { label: SHOW_ROW, chips: [chip(RETIRED_SWITCH, switchedRetired(chosen), chosen.retired)] },
    ...(labels === null ? [] : [labels]),
  ];
}
