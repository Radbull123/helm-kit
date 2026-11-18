// The board's filter rows (pages.py:148-155 at 5ae3cfa): the chips it shows and the list each one links to.
import type { components } from '../api/types.gen';
import type { ListQuery } from '../api/views';
import { filterChip, type FilterChip, type FilterGroup } from '../components/filters';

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
    filterChip(ALL, linkTo({ iteration: '' }), view.iteration === ''),
    ...view.iterations.map((name) => filterChip(name, linkTo({ iteration: name }), view.iteration === name)),
  ];
}

function statusChips(view: BoardView, linkTo: BoardLink): readonly FilterChip[] {
  return [
    filterChip(ALL, linkTo({ status: '' }), view.status === ''),
    ...STATUSES.map((name) => filterChip(name.replaceAll('_', ' '), linkTo({ status: name }), view.status === name)),
  ];
}

function sortChips(view: BoardView, linkTo: BoardLink): readonly FilterChip[] {
  const directed = SORT_KEYS.flatMap((key) => DIRECTIONS.map((direction) => filterChip(
    `${key} ${SORT_ARROWS[direction]}`, linkTo({ sort: key, dir: direction }), view.sort === key && view.direction === direction)));
  return [filterChip(DEFAULT_SORT, linkTo({ sort: '', dir: 'asc' }), view.sort === ''), ...directed];
}

// Turning the switch off also drops a chosen `retired` iteration, which would otherwise leave an empty board.
function showRetiredChip(view: BoardView, linkTo: BoardLink): FilterChip {
  const turnedOff: Partial<ListQuery<'board'>> = { retired: '', iteration: view.iteration === RETIRED_ITERATION ? '' : view.iteration };
  return filterChip(SHOW_RETIRED, linkTo(view.retired ? turnedOff : { retired: '1' }), view.retired);
}

export function boardGroups(view: BoardView, linkTo: BoardLink): readonly FilterGroup[] {
  return [
    { name: 'Iteration', chips: iterationChips(view, linkTo) },
    { name: 'Status', chips: statusChips(view, linkTo) },
    { name: 'Sort', chips: sortChips(view, linkTo) },
    { name: 'Show', chips: [showRetiredChip(view, linkTo)] },
  ];
}
