// The decisions list: what its address offers.
import type { AddressSpec, Chosen } from '../lists/listAddress';
import { DECISION_COLUMNS, sortValuesOf } from '../lists/listColumns';
import { AUTHOR_GROUPS, DECISION_STATES } from '../lists/recordGroups';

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
