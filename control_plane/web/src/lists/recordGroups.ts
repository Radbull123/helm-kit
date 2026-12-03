// Which group a record falls in for a chip, a label or a count. The API holds the same rules as filters
// (api/record_keys.py), so each rule's cases are written by hand on both sides.
import type { DecisionListQuery, QuestionListQuery } from '../api/resources';

export type PriorityGroup = NonNullable<QuestionListQuery['priority']>;
export type AuthorGroup = NonNullable<DecisionListQuery['by']>;
export const NO_PRIORITY = 'none';
export const PRIORITY_GROUPS = ['P0', 'P1', 'P2', 'P3', NO_PRIORITY] as const satisfies readonly PriorityGroup[];
export const AUTHOR_GROUPS = ['owner', 'product', 'lead', 'default', 'inferred'] as const satisfies readonly AuthorGroup[];
export const OPEN_QUESTION_STATUSES = ['open', 'partial'] as const;
export const DECISION_STATES = ['waiting', 'active', 'replaced'] as const;
export type DecisionState = (typeof DECISION_STATES)[number];
// The raw statuses each decision chip asks the API for; a status in none of them counts only under "all".
export const DECISION_STATE_STATUSES = {
  waiting: ['pending-review'], active: ['active'], replaced: ['superseded', 'revoked'],
} as const satisfies Readonly<Record<DecisionState, readonly string[]>>;
