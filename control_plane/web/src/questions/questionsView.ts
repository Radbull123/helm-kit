// The questions list: what its address offers, and the rows and counted filters it asks the API for.
import type { QuestionListQuery } from '../api/resources';
import { facetsOf, type CountedRequests } from '../lists/facets';
import type { AddressSpec, Chosen } from '../lists/listAddress';
import { QUESTION_COLUMNS, sortValuesOf } from '../lists/listColumns';
import { OPEN_QUESTION_STATUSES, PRIORITY_GROUPS } from '../lists/recordGroups';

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
