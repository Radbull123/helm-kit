// History pages for the tests of the pages that draw them, shaped as GET /api/records/{id}/thread answers; every value invented.
import type { ThreadEntry, ThreadPage, Turn } from '../api/resources';

export const OWNERS_TURN: Turn = { whose: 'owner', record: 'EV-billing-9101', entry: null, problem: null };

export function threadEntry(id: string, rest: Partial<ThreadEntry> = {}): ThreadEntry {
  return { id, at: '2026-12-21T10:14:26Z', author: { kind: 'owner', label: 'Anna', agent: false }, entry_kind: 'comment', text: `Note ${id}`,
    picked: null, decision: null, verdict: null, before: null, after: null, ...rest };
}

export function threadPage(entries: readonly ThreadEntry[] = [], rest: Partial<ThreadPage> = {}): ThreadPage {
  return { total: entries.length, entries: [...entries], older: null, turn: OWNERS_TURN, mentions: [], acceptance_mentions: [], ...rest };
}
