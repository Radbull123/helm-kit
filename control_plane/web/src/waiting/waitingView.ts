// The waiting list on screen: what its address offers, the reads it asks the API for, its chips, the opened item and its
// neighbours, how long an item has waited and what the owner is asked. Which records wait, and why, is the server's.
import type { RecordKind, RecordReply, WaitingEntry, WaitingListQuery, WaitingReason } from '../api/resources';
import { countBy, labelRow, offeredModules, withoutFilter, type Chip, type ChipRow, type CountedRequests, type FacetItems } from '../lists/facets';
import { addressOf, hrefOf, LABEL_FIELD, type AddressSpec, type Chosen } from '../lists/listAddress';
import { NO_PRIORITY, PRIORITY_GROUPS, priorityGroup } from '../lists/recordGroups';
import { WAITING_PATH } from '../paths';
import { textSectionsOf } from '../record/recordFacts';
import { createdDay } from '../record/recordLabels';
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
  label: LABEL_FIELD,
} as const satisfies AddressSpec;
export type WaitingChosen = Chosen<typeof WAITING_ADDRESS>;

export type WaitingFacet = 'type' | 'module' | 'priority' | 'label';
export const WAITING_FACETS: readonly WaitingFacet[] = ['type', 'module', 'priority', 'label'];
// Only the dated orders are sent: priority is the API's own default.
const SORT_OF_ORDER = { priority: undefined, oldest: 'since', newest: '-since' } as const satisfies Readonly<Record<WaitingOrder, WaitingListQuery['sort']>>;
const TYPE_ROW = 'Type';
const MODULE_ROW = 'Module';
const PRIORITY_ROW = 'Priority';
const ORDER_ROW = 'Order';
const EVERY_TYPE_CHIP = 'All';
const ALL_CHIP = 'all';

/** The rows' read and each counted filter's: the type chips count every waiting record, module and priority leave out only
 * their own filter and need no order, and the label chips leave out the label: with none chosen they keep the order and so
 * share the rows' read, with one chosen they drop the order too and, with no other filter, share the type chips' read. */
export function requestsOf(chosen: WaitingChosen): CountedRequests<WaitingListQuery, WaitingFacet> {
  const rows: WaitingListQuery = {
    reason: chosen.type.length > 0 ? [...chosen.type] : undefined,
    module: chosen.module || undefined,
    priority: chosen.priority || undefined,
    sort: SORT_OF_ORDER[chosen.order],
    label: chosen.label || undefined,
  };
  return { rows, facets: { type: {}, module: withoutFilter(rows, 'module', 'sort'), priority: withoutFilter(rows, 'priority', 'sort'),
    label: chosen.label ? withoutFilter(rows, 'label', 'sort') : withoutFilter(rows, 'label') } };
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
  const labels = labelRow(chosen.label, facets.label?.map((item) => item.record), (label) => waitingHref(chosen, { label }));
  return [
    { label: TYPE_ROW, chips: [chip(EVERY_TYPE_CHIP, { type: [] }, chosen.type.length === 0, facets.type?.length),
      ...shownTypes.map((reason) => chip(REASON_LABELS[reason], { type: toggledTypes(chosen.type, reason) }, chosen.type.includes(reason),
        types && (types[reason] ?? 0)))] },
    { label: MODULE_ROW, chips: [chip(ALL_CHIP, { module: '' }, chosen.module === ''),
      ...moduleNames.map((name) => chip(name, { module: name }, chosen.module === name, modules && (modules[name] ?? 0)))] },
    { label: PRIORITY_ROW, chips: [chip(ALL_CHIP, { priority: '' }, chosen.priority === ''),
      ...priorityGroups.map((group) => chip(group, { priority: group }, chosen.priority === group, priorities && (priorities[group] ?? 0)))] },
    { label: ORDER_ROW, chips: WAITING_ORDERS.map((order) => chip(order, { order }, chosen.order === order)) },
    ...(labels === null ? [] : [labels]),
  ];
}

function namedRowOf(items: readonly WaitingEntry[], open: string): number {
  return open === '' ? -1 : items.findIndex((entry) => entry.record.id === open || (entry.verdict && entry.bound.id === open));
}

/** Whether the address names a listed row, so a narrow window may hide the list for its pane. */
export function isNamedRow(items: readonly WaitingEntry[], open: string): boolean {
  return namedRowOf(items, open) !== -1;
}

/** The row the address opens: the first whose record it names, or whose reply is a verdict on the record it names; else the
 * first row, as the old page fell back. */
export function openedOf(items: readonly WaitingEntry[], open: string): number | null {
  if (items.length === 0) return null;
  return Math.max(namedRowOf(items, open), 0);
}

export interface WaitingSteps {
  readonly shown: WaitingEntry;
  readonly previous: WaitingEntry | null;
  readonly next: WaitingEntry | null;
  readonly place: string;
}

export function stepsOf(items: readonly WaitingEntry[], position: number): WaitingSteps | null {
  const shown = items[position];
  if (shown === undefined) return null;
  return { shown, previous: items[position - 1] ?? null, next: items[position + 1] ?? null, place: `${position + 1} of ${items.length}` };
}

const NO_PLACE = '';  // an item kept open after it left the list has no place in it

/** The opened item and its neighbours as the address names them; once a reply was sent from an item, that item's, and when
 * a re-read has dropped it from the list it stays shown, with the first row next. */
export function shownSteps(items: readonly WaitingEntry[], open: string, kept: WaitingEntry | null): WaitingSteps | null {
  if (kept === null) {
    const opened = openedOf(items, open);
    return opened === null ? null : stepsOf(items, opened);
  }
  const keptAt = items.findIndex((entry) => entry.record.id === kept.record.id);
  return keptAt === -1 ? { shown: kept, previous: null, next: items[0] ?? null, place: NO_PLACE } : stepsOf(items, keptAt);
}

const TODAY = 'today';
const ONE_DAY = '1 day';
const MILLISECONDS_PER_DAY = 86_400_000;

/** Whole days from the UTC day an item waits since to the browser's own today, as the old page counted to the server's. */
export function waited(waitsSince: string | null, now: Date): string {
  const since = createdDay(waitsSince);
  if (since === '') return '';
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const days = Math.round((today - Date.parse(since)) / MILLISECONDS_PER_DAY);
  if (days <= 0) return TODAY;
  return days === 1 ? ONE_DAY : `${days} days`;
}

const QUESTION_SECTION = 'Question';
// The heading each kind's writer puts options under: `harness ask` for a question, `harness escalate` for an escalation.
const OPTIONS_SECTION_OF_KIND: Readonly<Partial<Record<RecordKind, string>>> = { question: 'Options the team sees', escalation: 'Options' };
const DECISION_SECTION = 'Decision';

/** One text the owner is asked about, with the record it comes from, whose mentions link its ids. */
export interface AskedText {
  readonly text: string;
  readonly source: RecordReply;
}

function askedIn(source: RecordReply | null | undefined, name: string | undefined): AskedText | null {
  if (!source || name === undefined) return null;
  const section = textSectionsOf(source).find((shown) => shown.name === name);
  return section === undefined ? null : { text: section.text, source };
}

export function questionOf(entry: WaitingEntry): AskedText | null {
  return entry.record.kind === 'question' ? askedIn(entry.record, QUESTION_SECTION) : null;
}

/** The escalation's options when the item waits under one, else the record's own, each from its writer's heading. */
export function optionsOf(entry: WaitingEntry): AskedText | null {
  const source = entry.escalation ?? entry.record;
  return askedIn(source, OPTIONS_SECTION_OF_KIND[source.kind]);
}

/** What an answer or a verdict approves: the bound record's own section, as the server names it. */
export function approvedOf(entry: WaitingEntry): AskedText | null {
  const bound = [entry.record, entry.escalation, entry.held_answer].find((candidate) => candidate?.id === entry.bound.id);
  return askedIn(bound, entry.bound_section);
}

/** A lead's held answer, unless the reply binds to it, when the approved text already shows it. */
export function heldOf(entry: WaitingEntry): AskedText | null {
  const held = entry.held_answer;
  return held === null || held.id === entry.bound.id ? null : askedIn(held, DECISION_SECTION);
}
