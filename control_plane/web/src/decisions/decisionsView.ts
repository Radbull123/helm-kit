// The decisions list: what its address offers, the rows and counted filters it asks the API for, its chips and the rows it shows.
import type { DecisionListQuery } from '../api/resources';
import { countBy, facetsOf, labelRow, retiredRow, type Chip, type ChipRow, type CountedRequests, type FacetItems } from '../lists/facets';
import { addressOf, hrefOf, LABEL_FIELD, RETIRED_FIELD, type AddressSpec, type Chosen } from '../lists/listAddress';
import { DECISION_COLUMNS, sortValuesOf } from '../lists/listColumns';
import { authorGroup, AUTHOR_GROUPS, DECISION_STATE_STATUSES, DECISION_STATES, decisionState, type DecisionState } from '../lists/recordGroups';
import { DECISIONS_PATH } from '../paths';

const DEFAULT_DECISION_SORT = '-created';
const SHOW_ALL = 'all';
export const DECISIONS_ADDRESS = {
  state: { kind: 'choice', values: DECISION_STATES, fallback: '' },
  by: { kind: 'choice', values: AUTHOR_GROUPS, fallback: '' },
  q: { kind: 'text' },
  sort: { kind: 'choice', values: sortValuesOf(DECISION_COLUMNS), fallback: DEFAULT_DECISION_SORT },
  limit: { kind: 'switch', on: SHOW_ALL },
  retired: RETIRED_FIELD,
  label: LABEL_FIELD,
} as const satisfies AddressSpec;
export type DecisionsChosen = Chosen<typeof DECISIONS_ADDRESS>;

export type DecisionFacet = 'state' | 'by' | 'label';
export const DECISION_FACETS: readonly DecisionFacet[] = ['state', 'by', 'label'];
const DECISION_FACET_PARAMETERS = { state: 'status', by: 'by', label: 'label' } as const satisfies Readonly<Record<DecisionFacet, keyof DecisionListQuery>>;

// No server limit: the facets need whole lists anyway, so the 200-row cut is the screen's.
export function requestsOf(chosen: DecisionsChosen): CountedRequests<DecisionListQuery, DecisionFacet> {
  const rows: DecisionListQuery = {
    status: chosen.state === '' ? undefined : [...DECISION_STATE_STATUSES[chosen.state]],
    by: chosen.by || undefined,
    q: chosen.q || undefined,
    retired: chosen.retired || undefined,
    sort: chosen.sort,
    label: chosen.label || undefined,
  };
  return { rows, facets: facetsOf(rows, DECISION_FACET_PARAMETERS) };
}

export const DECISION_STATUS_ROW = 'Status';
const BY_ROW = 'By';
const ANYONE_CHIP = 'anyone';
// The state chips in the old page's words; the first, all, chooses no state.
const STATUS_CHIPS: readonly (readonly [DecisionState | '', string])[] = [
  ['', 'all'], ['waiting', 'waiting for approval'], ['active', 'active'], ['replaced', 'replaced'],
];

export function chipsOf(chosen: DecisionsChosen, facets: FacetItems<DecisionFacet>): readonly ChipRow[] {
  const hrefWith = (changed: Partial<DecisionsChosen>): string => hrefOf(DECISIONS_PATH, addressOf({ ...chosen, ...changed }, DECISIONS_ADDRESS));
  const chip = (text: string, changed: Partial<DecisionsChosen>, active: boolean, count: number | undefined): Chip =>
    ({ text, href: hrefWith(changed), active, count });
  const states = facets.state && countBy(facets.state, (item) => decisionState(item.status));
  const authors = facets.by && countBy(facets.by, authorGroup);
  const labels = labelRow(chosen.label, facets.label, (label) => hrefWith({ label }));
  return [
    { label: DECISION_STATUS_ROW, chips: STATUS_CHIPS.map(([state, text]) => chip(text, { state }, chosen.state === state,
      state === '' ? facets.state?.length : states && (states[state] ?? 0))) },
    { label: BY_ROW, chips: [chip(ANYONE_CHIP, { by: '' }, chosen.by === '', undefined),
      ...AUTHOR_GROUPS.map((group) => chip(group, { by: group }, chosen.by === group, authors && (authors[group] ?? 0)))] },
    retiredRow(chosen.retired, hrefWith({ retired: !chosen.retired })),
    ...(labels === null ? [] : [labels]),
  ];
}

// The old page showed this many rows; the list asks the API for all of them, so the cut is the screen's own.
export const DECISIONS_SHOWN = 200;

export function shownRows<Row>(rows: readonly Row[], showAll: boolean): readonly Row[] {
  return showAll ? rows : rows.slice(0, DECISIONS_SHOWN);
}

/** Whether the list left rows out, which is when "show all" is offered. */
export function isCut(shownCount: number, matchedCount: number): boolean {
  return shownCount < matchedCount;
}
