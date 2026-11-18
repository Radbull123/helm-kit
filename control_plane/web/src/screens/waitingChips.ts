// The Waiting list's filter rows: by type, each chip toggling its type alone; by module and priority with counts; by order.
import type { components } from '../api/types.gen';
import type { ListQuery } from '../api/views';
import { TYPE_LABELS } from '../blocks/waitingTypes';
import { filterChip, type FilterGroup } from '../components/filters';

type WaitingView = components['schemas']['WaitingView'];
type WaitingType = ListQuery<'waiting'>['type'][number];
export type WaitingLink = (changes: Partial<ListQuery<'waiting'>>) => string;

const ALL = 'all';
const ALL_TYPES = 'All';
const PRIORITIES = ['P0', 'P1', 'P2', 'P3', 'none'] as const;
const NO_PRIORITY = 'none';
const ORDERS = ['priority', 'oldest', 'newest'] as const;

/** The chosen types with `type` turned over, in the queue's order of types, as the server lists them. */
function toggled(types: readonly WaitingType[], chosen: readonly string[], type: WaitingType): WaitingType[] {
  return types.filter((name) => chosen.includes(name) !== (name === type));
}

export function waitingGroups(view: WaitingView, linkTo: WaitingLink): readonly FilterGroup[] {
  // The server lists exactly the waiting types (views/queue.py WAITING_TYPES); its model types them as text.
  const types = (view.types ?? []) as readonly WaitingType[];
  const offered = types.filter((name) => (view.counts[name] ?? 0) > 0 || view.chosen.includes(name));
  const total = Object.values(view.counts).reduce((sum, count) => sum + count, 0);
  // "none" is offered only when an item has no priority or it is the chosen one.
  const priorities = PRIORITIES.filter((name) => name !== NO_PRIORITY || view.priority_counts?.[name] || view.priority === name);
  return [
    { name: 'Type', chips: [filterChip(ALL_TYPES, linkTo({ type: [] }), view.chosen.length === 0, total),
      ...offered.map((name) => filterChip(TYPE_LABELS[name], linkTo({ type: toggled(types, view.chosen, name) }), view.chosen.includes(name), view.counts[name]))] },
    { name: 'Module', chips: [filterChip(ALL, linkTo({ module: '' }), view.module === ''),
      ...Object.entries(view.module_counts ?? {}).map(([name, count]) => filterChip(name, linkTo({ module: name }), view.module === name, count))] },
    { name: 'Priority', chips: [filterChip(ALL, linkTo({ priority: '' }), view.priority === ''),
      ...priorities.map((name) => filterChip(name, linkTo({ priority: name }), view.priority === name, view.priority_counts?.[name]))] },
    { name: 'Order', chips: ORDERS.map((name) => filterChip(name, linkTo({ order: name }), view.order === name)) },
  ];
}
