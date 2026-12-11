// Which group a record falls in for a chip, a label or a count. The API holds the same rules as filters
// (api/record_keys.py), so each rule's cases are written by hand on both sides.
import type { DecisionListQuery, QuestionListQuery, RecordSummary } from '../api/resources';
import { carriesMark, textOf } from '../record/recordFacts';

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

const OWNER_DECISION_PREFIX = 'D-T-';
const OWNER: AuthorGroup = 'owner';
const LEAD: AuthorGroup = 'lead';
// STANDARD section 4's decided_by prefixes, tried in this order; any other author is the lead.
const AUTHOR_PREFIXES: readonly (readonly [string, AuthorGroup])[] = [['human:', 'product'], ['default:', 'default'], ['inferred:', 'inferred']];
const BLOCKS_WRITTEN = 'true';  // front matter is read as text, so `blocking: true` arrives as the string

export function isOpenQuestion(summary: RecordSummary): boolean {
  return (OPEN_QUESTION_STATUSES as readonly (string | null)[]).includes(summary.status);
}

export function isBlocking(summary: RecordSummary): boolean {
  return summary.fields.blocking === BLOCKS_WRITTEN;
}

/** P0 to P3 as written; any other value, no priority included, is `none`. */
export function priorityGroup(value: unknown): PriorityGroup {
  const written = textOf(value);
  return PRIORITY_GROUPS.find((group) => group === written) ?? NO_PRIORITY;
}

export function authorGroup(summary: RecordSummary): AuthorGroup {
  if (summary.id.startsWith(OWNER_DECISION_PREFIX)) return OWNER;
  const decidedBy = textOf(summary.fields.decided_by);
  return AUTHOR_PREFIXES.find(([prefix]) => decidedBy.startsWith(prefix))?.[1] ?? LEAD;
}

export function decisionState(status: string | null): DecisionState | null {
  return DECISION_STATES.find((state) => (DECISION_STATE_STATUSES[state] as readonly string[]).includes(status ?? '')) ?? null;
}

/** The pill's status and the `retired` look's key. */
export const RETIRED_STATE = 'retired';

/** An iteration as text: a string as written, a whole number in its digits; any other value has none (the API's rule). */
export function iterationText(value: unknown): string | null {
  if (typeof value === 'string') return value;
  return typeof value === 'number' && Number.isInteger(value) ? String(value) : null;
}

export function isRetired(summary: RecordSummary): boolean {
  return carriesMark(summary.fields);
}
