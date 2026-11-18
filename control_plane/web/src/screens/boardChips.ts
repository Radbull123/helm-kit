// The board's filter rows (pages.py:148-155 at 5ae3cfa): the chips it shows and the list each one links to.
import type { components } from '../api/types.gen';
import type { ListQuery } from '../api/views';
import type { FilterChip, FilterGroup } from '../components/filters';

type BoardView = components['schemas']['BoardView'];
export type BoardLink = (changes: Partial<ListQuery<'board'>>) => string;
export const RETIRED_ITERATION = 'retired';
export const SHOW_RETIRED = 'Show retired';
const ALL = 'all';
const STATUSES = ['pending', 'in_progress', 'blocked', 'done'] as const;
const SORT_KEYS = ['created', 'ticket'] as const;
const SORT_ARROWS = { asc: '▲', desc: '▼' } as const;
const DIRECTIONS = ['asc', 'desc'] as const;
const DEFAULT_SORT = 'priority';

function iterationChips(view: BoardView, linkTo: BoardLink): readonly FilterChip[] {
  return [
    { text: ALL, to: linkTo({ iteration: '' }), active: view.iteration === '' },
    ...view.iterations.map((name) => ({ text: name, to: linkTo({ iteration: name }), active: view.iteration === name })),
  ];
}

function statusChips(view: BoardView, linkTo: BoardLink): readonly FilterChip[] {
  return [
    { text: ALL, to: linkTo({ status: '' }), active: view.status === '' },
    ...STATUSES.map((name) => ({ text: name.replaceAll('_', ' '), to: linkTo({ status: name }), active: view.status === name })),
  ];
}

function sortChips(view: BoardView, linkTo: BoardLink): readonly FilterChip[] {
  const directed = SORT_KEYS.flatMap((key) => DIRECTIONS.map((direction) => ({
    text: `${key} ${SORT_ARROWS[direction]}`,
    to: linkTo({ sort: key, dir: direction }),
    active: view.sort === key && view.direction === direction,
  })));
  return [{ text: DEFAULT_SORT, to: linkTo({ sort: '', dir: 'asc' }), active: view.sort === '' }, ...directed];
}

// Turning the switch off also drops a chosen `retired` iteration, which would otherwise leave an empty board.
function showRetiredChip(view: BoardView, linkTo: BoardLink): FilterChip {
  const turnedOff: Partial<ListQuery<'board'>> = { retired: '', iteration: view.iteration === RETIRED_ITERATION ? '' : view.iteration };
  return { text: SHOW_RETIRED, to: linkTo(view.retired ? turnedOff : { retired: '1' }), active: view.retired };
}

export function boardGroups(view: BoardView, linkTo: BoardLink): readonly FilterGroup[] {
  return [
    { name: 'Iteration', chips: iterationChips(view, linkTo) },
    { name: 'Status', chips: statusChips(view, linkTo) },
    { name: 'Sort', chips: sortChips(view, linkTo) },
    { name: 'Show', chips: [showRetiredChip(view, linkTo)] },
  ];
}
