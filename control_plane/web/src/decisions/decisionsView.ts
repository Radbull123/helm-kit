// The decisions list: what its address offers, and the rows and counted filters it asks the API for.
import type { DecisionListQuery } from '../api/resources';
import { facetsOf, type CountedRequests } from '../lists/facets';
import type { AddressSpec, Chosen } from '../lists/listAddress';
import { DECISION_COLUMNS, sortValuesOf } from '../lists/listColumns';
import { AUTHOR_GROUPS, DECISION_STATE_STATUSES, DECISION_STATES } from '../lists/recordGroups';

const DEFAULT_DECISION_SORT = '-created';
const SHOW_ALL = 'all';
export const DECISIONS_ADDRESS = {
  state: { kind: 'choice', values: DECISION_STATES, fallback: '' },
  by: { kind: 'choice', values: AUTHOR_GROUPS, fallback: '' },
  q: { kind: 'text' },
  sort: { kind: 'choice', values: sortValuesOf(DECISION_COLUMNS), fallback: DEFAULT_DECISION_SORT },
  limit: { kind: 'switch', on: SHOW_ALL },
} as const satisfies AddressSpec;
export type DecisionsChosen = Chosen<typeof DECISIONS_ADDRESS>;

export type DecisionFacet = 'state' | 'by';
export const DECISION_FACETS: readonly DecisionFacet[] = ['state', 'by'];
const DECISION_FACET_PARAMETERS = { state: 'status', by: 'by' } as const satisfies Readonly<Record<DecisionFacet, keyof DecisionListQuery>>;

// No server limit: the facets need whole lists anyway, so the 200-row cut is the screen's.
export function requestsOf(chosen: DecisionsChosen): CountedRequests<DecisionListQuery, DecisionFacet> {
  const rows: DecisionListQuery = {
    status: chosen.state === '' ? undefined : [...DECISION_STATE_STATUSES[chosen.state]],
    by: chosen.by || undefined,
    q: chosen.q || undefined,
    sort: chosen.sort,
  };
  return { rows, facets: facetsOf(rows, DECISION_FACET_PARAMETERS) };
}
