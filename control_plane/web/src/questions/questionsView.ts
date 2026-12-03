// The questions list: what its address offers.
import type { AddressSpec, Chosen } from '../lists/listAddress';
import { QUESTION_COLUMNS, sortValuesOf } from '../lists/listColumns';
import { PRIORITY_GROUPS } from '../lists/recordGroups';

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
