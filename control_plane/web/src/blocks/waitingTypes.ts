// What waits on the owner, by type: its label in the queue and in the confirm panel, and which types a verdict answers.
import type { components } from '../api/types.gen';

export type WaitingItem = components['schemas']['WaitingItem'];
export type ReplyType = WaitingItem['type'];

export const TYPE_LABELS = {
  escalation: 'Escalation', 'held-default': 'Held default', 'lead-answer': 'Lead answer', 'owner-question': 'Owner question',
  'helm-question': 'Helm question', decision: 'Decision', 'open-question': 'Open question',
} as const satisfies Record<ReplyType, string>;
export const NOT_WAITING_LABEL = 'Not in Waiting for you';
export const VERDICT_TYPES: readonly ReplyType[] = ['held-default', 'decision'];

export function typeLabel(type: ReplyType | null | undefined): string {
  return type ? TYPE_LABELS[type] : NOT_WAITING_LABEL;
}
