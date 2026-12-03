// The questions list: what its address offers, the rows and counted filters it asks the API for, and its chips.
import type { QuestionListQuery, RecordSummary } from '../api/resources';
import { countBy, facetsOf, type Chip, type ChipRow, type CountedRequests, type FacetItems } from '../lists/facets';
import { addressOf, hrefOf, type AddressSpec, type Chosen } from '../lists/listAddress';
import { QUESTION_COLUMNS, sortValuesOf } from '../lists/listColumns';
import { isBlocking, isOpenQuestion, NO_PRIORITY, OPEN_QUESTION_STATUSES, PRIORITY_GROUPS, priorityGroup } from '../lists/recordGroups';
import { QUESTIONS_PATH } from '../paths';

export const QUESTION_STATES = ['open', 'all'] as const;
export const OPEN_STATE = 'open';
const DEFAULT_QUESTION_SORT = 'priority';
const SWITCH_ON = '1';
export const QUESTIONS_ADDRESS = {
  state: { kind: 'choice', values: QUESTION_STATES, fallback: OPEN_STATE },
  module: { kind: 'name' },
  priority: { kind: 'choice', values: PRIORITY_GROUPS, fallback: '' },
  blocking: { kind: 'switch', on: SWITCH_ON },
  q: { kind: 'text' },
  sort: { kind: 'choice', values: sortValuesOf(QUESTION_COLUMNS), fallback: DEFAULT_QUESTION_SORT },
} as const satisfies AddressSpec;
export type QuestionsChosen = Chosen<typeof QUESTIONS_ADDRESS>;

export type QuestionFacet = 'state' | 'module' | 'priority' | 'blocking';
export const QUESTION_FACETS: readonly QuestionFacet[] = ['state', 'module', 'priority', 'blocking'];
// The API parameter each counted filter sets, so its chips are counted from the rows' request without it.
const QUESTION_FACET_PARAMETERS = {
  state: 'status', module: 'module', priority: 'priority', blocking: 'blocking',
} as const satisfies Readonly<Record<QuestionFacet, keyof QuestionListQuery>>;

export function requestsOf(chosen: QuestionsChosen): CountedRequests<QuestionListQuery, QuestionFacet> {
  const rows: QuestionListQuery = {
    status: chosen.state === OPEN_STATE ? [...OPEN_QUESTION_STATUSES] : undefined,
    module: chosen.module || undefined,
    priority: chosen.priority || undefined,
    blocking: chosen.blocking || undefined,
    q: chosen.q || undefined,
    sort: chosen.sort,
  };
  return { rows, facets: facetsOf(rows, QUESTION_FACET_PARAMETERS) };
}

const SHOW_ROW = 'Show';
const MODULE_ROW = 'Module';
const PRIORITY_ROW = 'Priority';
const BLOCKS_ROW = 'Blocks';
const ALL_CHIP = 'all';
const ANY_CHIP = 'any';
const BLOCKS_CHIP = 'blocks work';

export function chipsOf(chosen: QuestionsChosen, facets: FacetItems<QuestionFacet>, memoryModules: readonly string[]): readonly ChipRow[] {
  const chip = (text: string, changed: Partial<QuestionsChosen>, active: boolean, count: number | undefined): Chip =>
    ({ text, href: hrefOf(QUESTIONS_PATH, addressOf({ ...chosen, ...changed }, QUESTIONS_ADDRESS)), active, count });
  const states = facets.state && countBy(facets.state, (item) => (isOpenQuestion(item) ? OPEN_STATE : null));
  const modules = facets.module && countBy(facets.module, (item) => item.module);
  const priorities = facets.priority && countBy(facets.priority, (item) => priorityGroup(item.fields.priority));
  const blocking = facets.blocking && countBy(facets.blocking, (item) => (isBlocking(item) ? BLOCKS_CHIP : null));
  const moduleNames = offeredModules(memoryModules, facets.module);
  // The `none` chip shows only when it counts something or is the one chosen, as the old page drew it.
  const priorityGroups = PRIORITY_GROUPS.filter((group) => group !== NO_PRIORITY || (priorities?.[group] ?? 0) > 0 || chosen.priority === group);
  return [
    { label: SHOW_ROW, chips: QUESTION_STATES.map((state) => chip(state, { state }, chosen.state === state,
      state === OPEN_STATE ? states && (states[OPEN_STATE] ?? 0) : facets.state?.length)) },
    { label: MODULE_ROW, chips: [chip(ALL_CHIP, { module: '' }, chosen.module === '', undefined),
      ...moduleNames.map((name) => chip(name, { module: name }, chosen.module === name, modules && (modules[name] ?? 0)))] },
    { label: PRIORITY_ROW, chips: [chip(ALL_CHIP, { priority: '' }, chosen.priority === '', undefined),
      ...priorityGroups.map((group) => chip(group, { priority: group }, chosen.priority === group, priorities && (priorities[group] ?? 0)))] },
    { label: BLOCKS_ROW, chips: [chip(ANY_CHIP, { blocking: false }, !chosen.blocking, undefined),
      chip(BLOCKS_CHIP, { blocking: true }, chosen.blocking, blocking && (blocking[BLOCKS_CHIP] ?? 0))] },
  ];
}

/** The modules the questions screen offers: memory's, and those of the questions every other filter keeps, sorted. */
export function offeredModules(memoryModules: readonly string[], moduleFacet: readonly RecordSummary[] | undefined): readonly string[] {
  const named = [...memoryModules, ...(moduleFacet ?? []).map((item) => item.module)];
  return [...new Set(named)].filter((name) => name !== '').sort();
}

/** The module the screen may send: the address's when offered, none when not, and null until the reads that tell have answered. */
export function offeredModule(written: string, memoryModules: readonly string[] | undefined, moduleFacet: readonly RecordSummary[] | undefined): string | null {
  if (written === '') return '';
  if (offeredModules(memoryModules ?? [], moduleFacet).includes(written)) return written;
  return memoryModules === undefined || moduleFacet === undefined ? null : '';
}
