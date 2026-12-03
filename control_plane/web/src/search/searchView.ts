// Search: the text its address carries, the id spellings it tries in order, and the record it opens when one is found.
import type { RecordRef, RecordSummary } from '../api/resources';
import type { AddressSpec } from '../lists/listAddress';

export const SEARCH_ADDRESS = { q: { kind: 'text' } } as const satisfies AddressSpec;
/** Title hits are cut here on the server, as the old page cut them. */
export const SEARCH_LIMIT = 100;
// `q-billing-9001` is `Q-billing-9001`: an id's first two letters may be its only capitals.
const CAPITALISED_PREFIX = 2;

export function spellingsOf(text: string): readonly string[] {
  const typed = text.trim();
  const capitalisedPrefix = typed.slice(0, CAPITALISED_PREFIX).toUpperCase() + typed.slice(CAPITALISED_PREFIX).toLowerCase();
  return [...new Set([typed, typed.toUpperCase(), capitalisedPrefix])];
}

export function jumpTarget(found: readonly RecordSummary[], spellings: readonly string[]): RecordRef | null {
  for (const spelling of spellings) {
    const record = found.find((item) => item.id === spelling);
    if (record !== undefined) return { id: record.id, kind: record.kind };
  }
  return null;
}
