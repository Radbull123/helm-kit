// Waiting entries for the waiting rules' tests, shaped as GET /api/waiting answers them; every value invented.
import type { RecordKind, RecordReply, WaitingEntry, WaitingReason } from '../api/resources';
import { reply } from '../record/replyFixtures';

export const OWN_SECTION = 'What the team would do';

export function record(kind: RecordKind, id: string, module = 'billing', priority: string | null = null,
  sections: Readonly<Record<string, string>> = {}): RecordReply {
  const written = Object.entries(sections).map(([name, text]) => ({ name, text }));
  return reply(kind, priority === null ? {} : { priority }, { id, module, sections: written });
}

export function entry(reason: WaitingReason, shown: RecordReply, rest: Partial<WaitingEntry> = {}): WaitingEntry {
  return {
    reason, record: shown, escalation: null, held_answer: null, bound: { id: shown.id, kind: shown.kind },
    bound_section: OWN_SECTION, verdict: false, waits_since: null, turn: { whose: 'owner', record: shown.id, entry: null, problem: null }, ...rest,
  };
}
