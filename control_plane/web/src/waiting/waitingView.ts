// The waiting list on screen: what its address offers, the reads it asks the API for, its chips, the opened item and its
// neighbours, how long an item has waited and what the owner is asked. Which records wait, and why, is the server's.
import type { WaitingEntry, WaitingListQuery, WaitingReason } from '../api/resources';
import { countBy, offeredModules, withoutFilter, type Chip, type ChipRow, type CountedRequests, type FacetItems } from '../lists/facets';
import { addressOf, hrefOf, type AddressSpec, type Chosen } from '../lists/listAddress';
import { NO_PRIORITY, PRIORITY_GROUPS, priorityGroup } from '../lists/recordGroups';
import { WAITING_PATH } from '../paths';
import { REASON_LABELS, WAITING_REASONS } from './reasonLabels';

export const WAITING_ORDERS = ['priority', 'oldest', 'newest'] as const;
export type WaitingOrder = (typeof WAITING_ORDERS)[number];
const DEFAULT_ORDER: WaitingOrder = 'priority';
// The old page's names, so its links and the decisions list's verdicts link open the same list.
export const WAITING_ADDRESS = {
  type: { kind: 'choices', values: WAITING_REASONS },
  module: { kind: 'name' },
  priority: { kind: 'choice', values: PRIORITY_GROUPS, fallback: '' },
  order: { kind: 'choice', values: WAITING_ORDERS, fallback: DEFAULT_ORDER },
  open: { kind: 'name' },
} as const satisfies AddressSpec;
export type WaitingChosen = Chosen<typeof WAITING_ADDRESS>;

export type WaitingFacet = 'type' | 'module' | 'priority';
export const WAITING_FACETS: readonly WaitingFacet[] = ['type', 'module', 'priority'];
// Only the dated orders are sent: priority is the API's own default.
const SORT_OF_ORDER = { priority: undefined, oldest: 'since', newest: '-since' } as const satisfies Readonly<Record<WaitingOrder, WaitingListQuery['sort']>>;
const TYPE_ROW = 'Type';
const MODULE_ROW = 'Module';
const PRIORITY_ROW = 'Priority';
const ORDER_ROW = 'Order';
const EVERY_TYPE_CHIP = 'All';
const ALL_CHIP = 'all';

/** The rows' read and each counted filter's: the type chips count every waiting record, module and priority leave out only
 * their own filter, and no count needs an order. */
export function requestsOf(chosen: WaitingChosen): CountedRequests<WaitingListQuery, WaitingFacet> {
  const rows: WaitingListQuery = {
    reason: chosen.type.length > 0 ? [...chosen.type] : undefined,
    module: chosen.module || undefined,
    priority: chosen.priority || undefined,
    sort: SORT_OF_ORDER[chosen.order],
  };
  return { rows, facets: { type: {}, module: withoutFilter(rows, 'module', 'sort'), priority: withoutFilter(rows, 'priority', 'sort') } };
}

/** The screen's address with some choices changed; an item stays open only when the change names one, as the old links did. */
export function waitingHref(chosen: WaitingChosen, changed: Partial<WaitingChosen>): string {
  return hrefOf(WAITING_PATH, addressOf({ ...chosen, open: '', ...changed }, WAITING_ADDRESS));
}

function toggledTypes(chosen: readonly WaitingReason[], reason: WaitingReason): readonly WaitingReason[] {
  return WAITING_REASONS.filter((name) => chosen.includes(name) !== (name === reason));
}

export function chipsOf(chosen: WaitingChosen, facets: FacetItems<WaitingFacet, WaitingEntry>): readonly ChipRow[] {
  const chip = (text: string, changed: Partial<WaitingChosen>, active: boolean, count?: number): Chip =>
    ({ text, href: waitingHref(chosen, changed), active, count });
  const types = facets.type && countBy(facets.type, (entry) => entry.reason);
  const modules = facets.module && countBy(facets.module, (entry) => entry.record.module);
  const priorities = facets.priority && countBy(facets.priority, (entry) => priorityGroup(entry.record.fields.priority));
  // A type chip, and the none chip, show only when they count something or are chosen, as the old page drew them.
  const shownTypes = WAITING_REASONS.filter((reason) => (types?.[reason] ?? 0) > 0 || chosen.type.includes(reason));
  const priorityGroups = PRIORITY_GROUPS.filter((group) => group !== NO_PRIORITY || (priorities?.[group] ?? 0) > 0 || chosen.priority === group);
  const moduleNames = offeredModules([], facets.type?.map((entry) => entry.record));
  return [
    { label: TYPE_ROW, chips: [chip(EVERY_TYPE_CHIP, { type: [] }, chosen.type.length === 0, facets.type?.length),
      ...shownTypes.map((reason) => chip(REASON_LABELS[reason], { type: toggledTypes(chosen.type, reason) }, chosen.type.includes(reason),
        types && (types[reason] ?? 0)))] },
    { label: MODULE_ROW, chips: [chip(ALL_CHIP, { module: '' }, chosen.module === ''),
      ...moduleNames.map((name) => chip(name, { module: name }, chosen.module === name, modules && (modules[name] ?? 0)))] },
    { label: PRIORITY_ROW, chips: [chip(ALL_CHIP, { priority: '' }, chosen.priority === ''),
      ...priorityGroups.map((group) => chip(group, { priority: group }, chosen.priority === group, priorities && (priorities[group] ?? 0)))] },
    { label: ORDER_ROW, chips: WAITING_ORDERS.map((order) => chip(order, { order }, chosen.order === order)) },
  ];
}
