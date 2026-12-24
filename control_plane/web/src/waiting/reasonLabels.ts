// The waiting reasons in the server's order of precedence, and how each reads on screen; which one holds is the server's.
import type { WaitingReason } from '../api/resources';

export const WAITING_REASONS = ['escalation', 'held-default', 'lead-answer', 'owner-question', 'helm-question', 'decision',
  'agent-question', 'proposed-item', 'unreadable'] as const satisfies readonly WaitingReason[];
// A reason the server adds is missing here and this line stops vue-tsc; one it drops already fails `satisfies` above.
type UnlistedReason = Exclude<WaitingReason, (typeof WAITING_REASONS)[number]>;
export const WAITING_REASONS_AGREE: [UnlistedReason] extends [never] ? true : UnlistedReason = true;

export const REASON_LABELS = {
  escalation: 'Escalation', 'held-default': 'Held default', 'lead-answer': 'Lead answer',
  'owner-question': 'Owner question', 'helm-question': 'Helm question', decision: 'Decision',
  'agent-question': 'Agent question', 'proposed-item': 'Checklist item', unreadable: 'Cannot be read',
} as const satisfies Record<WaitingReason, string>;
