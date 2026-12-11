// Search: the text its address carries, the id spellings it tries in order, and the record it opens when one is found, with the two reads it makes and the retired switch in its toolbar.
import type { RecordListQuery, RecordRef, RecordSummary } from '../api/resources';
import { retiredRow, type ChipRow } from '../lists/facets';
import { addressOf, FILTER_TEXT_MAX, hrefOf, RETIRED_FIELD, type AddressSpec, type Chosen } from '../lists/listAddress';
import { SEARCH_PATH } from '../paths';

export const SEARCH_ADDRESS = { q: { kind: 'text' }, retired: RETIRED_FIELD } as const satisfies AddressSpec;
export type SearchChosen = Chosen<typeof SEARCH_ADDRESS>;
/** Title hits are cut here on the server, as the old page cut them. */
export const SEARCH_LIMIT = 100;

export interface SearchReads {
  readonly found: RecordListQuery;
  readonly hits: RecordListQuery;
}

/** The id read always asks for retired records, so an id opens its record whatever its state; the title hits ask only when the switch is on. */
export function searchReads(text: string, retired: boolean): SearchReads {
  return { found: { id: [...spellingsOf(text)], retired: true }, hits: { q: text, limit: SEARCH_LIMIT, retired: retired || undefined } };
}

export function searchChips(chosen: SearchChosen): readonly ChipRow[] {
  return [retiredRow(chosen.retired, hrefOf(SEARCH_PATH, addressOf({ ...chosen, retired: !chosen.retired }, SEARCH_ADDRESS)))];
}
// `q-billing-9001` is `Q-billing-9001`: an id's first two letters may be its only capitals.
const CAPITALISED_PREFIX = 2;

export function spellingsOf(text: string): readonly string[] {
  const typed = text.trim();
  const capitalisedPrefix = typed.slice(0, CAPITALISED_PREFIX).toUpperCase() + typed.slice(CAPITALISED_PREFIX).toLowerCase();
  // Upper-casing can lengthen text ("ß" is "SS"); the API refuses a filter past its bound, and no id that long exists.
  const withinBound = [typed, typed.toUpperCase(), capitalisedPrefix].filter((spelling) => Array.from(spelling).length <= FILTER_TEXT_MAX);
  return [...new Set(withinBound)];
}

export function jumpTarget(found: readonly RecordSummary[], spellings: readonly string[]): RecordRef | null {
  for (const spelling of spellings) {
    const record = found.find((item) => item.id === spelling);
    if (record !== undefined) return { id: record.id, kind: record.kind };
  }
  return null;
}
